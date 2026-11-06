"""GreenOps Monitoring Collection Scheduler and Execution Engine.

Orchestrates metric collection across all hardware extraction modules, manages the
in-memory buffer, dispatches batches to HTTP and local file fallback exporters,
and maintains precise, drift-compensated polling intervals.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.memory_collector import MemoryCollector
from monitoring.collectors.network_collector import NetworkCollector
from monitoring.config.settings import settings
from monitoring.engine.buffer import TelemetryBuffer
from monitoring.exporters.file_exporter import FileExporter
from monitoring.exporters.http_exporter import HTTPExporter
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)

logger = logging.getLogger("greenops.monitoring.engine.scheduler")


class CollectionEngine:
    """Core telemetry collection and transmission engine."""

    def __init__(
        self,
        polling_interval: Optional[int] = None,
        buffer: Optional[TelemetryBuffer] = None,
        http_exporter: Optional[HTTPExporter] = None,
        file_exporter: Optional[FileExporter] = None,
    ) -> None:
        self.polling_interval: int = polling_interval or settings.polling_interval_seconds
        self.server_id: str = settings.get_or_create_server_id()

        self.cpu_collector: CPUCollector = CPUCollector()
        self.memory_collector: MemoryCollector = MemoryCollector()
        self.disk_collector: DiskCollector = DiskCollector()
        self.network_collector: NetworkCollector = NetworkCollector()

        self.buffer: TelemetryBuffer = buffer or TelemetryBuffer()
        self.http_exporter: HTTPExporter = http_exporter or HTTPExporter()
        self.file_exporter: FileExporter = file_exporter or FileExporter()

        self._shutdown_event: threading.Event = threading.Event()
        self.is_running: bool = False

    def _harvest_cycle(self) -> Optional[SystemTelemetryPayload]:
        logger.debug("Starting telemetry harvest cycle for server_id=%s", self.server_id)

        cpu_data = self.cpu_collector.collect()
        memory_data = self.memory_collector.collect()
        disk_data = self.disk_collector.collect()
        network_data = self.network_collector.collect()

        if not (cpu_data and memory_data and disk_data and network_data):
            logger.warning("One or more hardware collectors returned empty data; skipping sample.")
            return None

        try:
            payload = SystemTelemetryPayload(
                server_id=self.server_id,
                timestamp_utc=datetime.now(timezone.utc),
                cpu=CPUStats(**cpu_data),
                memory=MemoryStats(**memory_data),
                disk=DiskStats(**disk_data),
                network=NetworkStats(**network_data),
            )
            self.buffer.push(payload)
            logger.debug("Successfully buffered telemetry payload. Queue depth: %d", len(self.buffer))
            return payload
        except Exception as exc:
            logger.error("Failed to construct or enqueue telemetry payload: %s", exc, exc_info=True)
            return None

    def _transmit_cycle(self) -> None:
        if self.buffer.is_empty:
            return

        batch = self.buffer.flush()
        if not batch:
            return

        logger.debug("Attempting transmission of %d telemetry records", len(batch))

        success = self.http_exporter.export(batch)

        if not success:
            logger.warning(
                "Primary HTTP transmission failed; routing %d records to local disk spool.",
                len(batch),
            )
            self.file_exporter.export(batch)
        else:
            self._attempt_spool_backfill()

    def _attempt_spool_backfill(self) -> None:
        try:
            spooled_records = self.file_exporter.read_spool(delete_after_read=False)
            if spooled_records:
                logger.info("Attempting backfill of %d spooled offline records", len(spooled_records))
                if self.http_exporter.export(spooled_records):
                    self.file_exporter.read_spool(delete_after_read=True)
                    logger.info("Successfully backfilled and cleaned up spooled offline records.")
        except Exception as exc:
            logger.debug("Spool backfill attempt encountered error: %s", exc)

    def run(self) -> None:
        self.is_running = True
        self._shutdown_event.clear()

        logger.info(
            "GreenOps CollectionEngine started (server_id=%s, polling_interval=%ds)",
            self.server_id,
            self.polling_interval,
        )

        while not self._shutdown_event.is_set():
            cycle_start = time.monotonic()

            try:
                self._harvest_cycle()
                self._transmit_cycle()
            except Exception as exc:
                logger.error("Unhandled error during telemetry cycle: %s", exc, exc_info=True)

            elapsed = time.monotonic() - cycle_start
            sleep_duration = max(0.0, float(self.polling_interval) - elapsed)

            logger.debug(
                "Cycle finished in %.3fs; sleeping for %.3fs (drift compensation)",
                elapsed,
                sleep_duration,
            )

            if self._shutdown_event.wait(timeout=sleep_duration):
                break

        self._shutdown_drain()
        self.is_running = False
        logger.info("GreenOps CollectionEngine stopped cleanly.")

    def stop(self) -> None:
        logger.info("Stop signal received; signaling shutdown event...")
        self._shutdown_event.set()

    def _shutdown_drain(self) -> None:
        if not self.buffer.is_empty:
            logger.info("Draining remaining %d buffered items during shutdown...", len(self.buffer))
            self._transmit_cycle()
        self.http_exporter.close()

