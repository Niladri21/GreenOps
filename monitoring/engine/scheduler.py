"""GreenOps Monitoring Collection Scheduler and Execution Engine.

Orchestrates metric collection across all hardware extraction modules, manages the
in-memory buffer, and dispatches batches directly to the primary CSVExporter for
historical ML dataset generation, with optional HTTP fallback routing.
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
from monitoring.exporters.base import BaseExporter
from monitoring.exporters.csv_exporter import CSVExporter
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
    """Core telemetry collection and dispatch engine."""

    def __init__(
        self,
        polling_interval: Optional[int] = None,
        buffer: Optional[TelemetryBuffer] = None,
        primary_exporter: Optional[BaseExporter] = None,
        batch_size: int = 100,
    ) -> None:
        """Initialize the collection engine with collectors and exporters.

        Defaults primary_exporter to CSVExporter to eliminate localhost connection
        errors (WinError 10061) when running standalone without an active HTTP backend.
        """
        self.polling_interval: int = polling_interval or settings.polling_interval_seconds
        self.batch_size: int = batch_size
        self.server_id: str = settings.get_or_create_server_id()

        self.cpu_collector: CPUCollector = CPUCollector()
        self.memory_collector: MemoryCollector = MemoryCollector()
        self.disk_collector: DiskCollector = DiskCollector()
        self.network_collector: NetworkCollector = NetworkCollector()

        self.buffer: TelemetryBuffer = buffer or TelemetryBuffer()
        # Default primary exporter is CSVExporter for standalone reliability
        self.primary_exporter: BaseExporter = primary_exporter or CSVExporter()

        self._shutdown_event: threading.Event = threading.Event()
        self.is_running: bool = False

    def _harvest_cycle(self) -> Optional[SystemTelemetryPayload]:
        """Harvest metrics from all collectors with safe fallbacks for missing sensors."""
        logger.debug("Starting telemetry harvest cycle for server_id=%s", self.server_id)

        cpu_data = self.cpu_collector.collect()
        memory_data = self.memory_collector.collect()
        disk_data = self.disk_collector.collect()
        network_data = self.network_collector.collect()

        # Resilient fallbacks: prevent dropping the harvest if a sensor is missing
        cpu_model = (
            CPUStats(**cpu_data)
            if cpu_data
            else CPUStats(usage_percent=0.0)
        )
        memory_model = (
            MemoryStats(**memory_data)
            if memory_data
            else MemoryStats(total_bytes=0, available_bytes=0, used_bytes=0, usage_percent=0.0)
        )
        disk_model = (
            DiskStats(**disk_data)
            if disk_data
            else DiskStats(total_bytes=0, used_bytes=0, free_bytes=0, usage_percent=0.0)
        )
        network_model = (
            NetworkStats(**network_data)
            if network_data
            else NetworkStats(bytes_sent=0, bytes_recv=0)
        )

        try:
            payload = SystemTelemetryPayload(
                server_id=self.server_id,
                timestamp_utc=datetime.now(timezone.utc),
                cpu=cpu_model,
                memory=memory_model,
                disk=disk_model,
                network=network_model,
            )
            self.buffer.push(payload)
            logger.debug("Successfully buffered telemetry payload. Queue depth: %d", len(self.buffer))
            return payload
        except Exception as exc:
            logger.error("Failed to construct or enqueue telemetry payload: %s", exc, exc_info=True)
            return None

    def _transmit_cycle(self) -> None:
        """Flush queued telemetry payloads in bounded batches and dispatch to primary exporter."""
        if self.buffer.is_empty:
            return

        batch = self.buffer.flush(batch_size=self.batch_size)
        if not batch:
            return

        logger.debug("Dispatching %d telemetry records to %s", len(batch), self.primary_exporter.__class__.__name__)
        success = self.primary_exporter.export(batch)

        if success:
            logger.info(
                "Successfully exported %d telemetry records to %s",
                len(batch),
                getattr(self.primary_exporter, "filepath", self.primary_exporter.__class__.__name__),
            )
        else:
            logger.warning(
                "Primary export via %s failed for %d records.",
                self.primary_exporter.__class__.__name__,
                len(batch),
            )

    def run(self) -> None:
        """Execute the continuous, drift-compensated collection and dispatch loop."""
        self.is_running = True
        logger.info(
            "GreenOps CollectionEngine started (server_id=%s, polling_interval=%ds, exporter=%s)",
            self.server_id,
            self.polling_interval,
            self.primary_exporter.__class__.__name__,
        )

        while not self._shutdown_event.is_set():
            cycle_start = time.monotonic()

            try:
                self._harvest_cycle()
                self._transmit_cycle()
            except Exception as exc:
                logger.error("Error encountered in collection engine cycle: %s", exc, exc_info=True)

            # Drift compensation with 2.0-second safety floor
            elapsed = time.monotonic() - cycle_start
            sleep_duration = max(2.0, self.polling_interval - elapsed)

            logger.debug(
                "Collection cycle latency: %.3fs. Sleeping for %.3fs",
                elapsed,
                sleep_duration,
            )

            # Responsive shutdown wait
            if self._shutdown_event.wait(timeout=sleep_duration):
                break

        # Flush any lingering telemetry records during shutdown
        logger.info("CollectionEngine shutdown signal recognized. Performing final queue flush...")
        self._transmit_cycle()
        self.is_running = False
        logger.info("GreenOps CollectionEngine halted cleanly.")

    def stop(self) -> None:
        """Signal the engine to terminate gracefully."""
        logger.info("Stopping CollectionEngine...")
        self._shutdown_event.set()
