"""GreenOps Monitoring Collection Scheduler and Execution Engine.

Orchestrates metric collection across all hardware extraction modules, manages the
in-memory buffer, and dispatches batches using two-phase commit acknowledgment to ensure
telemetry is never silently dropped on export failures.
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
        fallback_exporter: Optional[BaseExporter] = None,
        batch_size: int = 100,
    ) -> None:
        """Initialize the collection engine with collectors and exporters.

        In accordance with Architecture 2 reliability rules:
        - When primary_exporter_type is 'csv', HTTPExporter is NOT initialized,
          preventing socket allocations and WinError 10061 connection errors.
        - When primary_exporter_type is 'http', FileExporter is paired as fallback.
        """
        self.polling_interval: int = polling_interval or settings.polling_interval_seconds
        self.batch_size: int = batch_size
        self.server_id: str = settings.get_or_create_server_id()

        self.cpu_collector: CPUCollector = CPUCollector()
        self.memory_collector: MemoryCollector = MemoryCollector()
        self.disk_collector: DiskCollector = DiskCollector()
        self.network_collector: NetworkCollector = NetworkCollector()

        self.buffer: TelemetryBuffer = buffer or TelemetryBuffer()

        # Configurable exporter wiring
        if primary_exporter is not None:
            self.primary_exporter: BaseExporter = primary_exporter
            self.fallback_exporter: Optional[BaseExporter] = fallback_exporter
        elif settings.primary_exporter_type.lower() == "http":
            logger.info("Initializing HTTPExporter as primary sink with FileExporter fallback.")
            self.primary_exporter = HTTPExporter()
            self.fallback_exporter = fallback_exporter or FileExporter()
        else:
            logger.info(
                "Initializing CSVExporter as primary sink (%s). HTTP integration inactive.",
                settings.csv_export_file_path,
            )
            self.primary_exporter = CSVExporter(filepath=settings.csv_export_file_path)
            self.fallback_exporter = fallback_exporter

        self._shutdown_event: threading.Event = threading.Event()
        self.is_running: bool = False

    def _harvest_cycle(self) -> Optional[SystemTelemetryPayload]:
        """Harvest metrics from all collectors with safe fallbacks for missing sensors."""
        logger.debug("Starting telemetry harvest cycle for server_id=%s", self.server_id)

        cpu_data = self.cpu_collector.collect()
        memory_data = self.memory_collector.collect()
        disk_data = self.disk_collector.collect()
        network_data = self.network_collector.collect()

        cpu_model = CPUStats(**cpu_data) if cpu_data else CPUStats(usage_percent=0.0)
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
            logger.debug("Buffered telemetry payload. Queue depth: %d", len(self.buffer))
            return payload
        except Exception as exc:
            logger.error("Failed to construct or enqueue telemetry payload: %s", exc, exc_info=True)
            return None

    def _transmit_cycle(self) -> None:
        """Dispatch queued telemetry records using two-phase commit acknowledgment.

        Critical Invariant:
        Records are NEVER removed from the buffer prior to confirmed export success.
        If the primary exporter fails, the records either route to fallback or remain
        in the buffer for the next retry interval.
        """
        if self.buffer.is_empty:
            return

        # Phase 1: Peek without popping
        batch = self.buffer.peek(batch_size=self.batch_size)
        if not batch:
            return

        batch_count = len(batch)
        logger.debug(
            "Dispatching %d telemetry records to %s",
            batch_count,
            self.primary_exporter.__class__.__name__,
        )

        try:
            success = self.primary_exporter.export(batch)
        except Exception as exc:
            logger.error(
                "Unhandled exception in primary exporter %s: %s",
                self.primary_exporter.__class__.__name__,
                exc,
                exc_info=True,
            )
            success = False

        if success:
            # Phase 2: Acknowledge and pop only upon confirmed export
            self.buffer.ack(batch_count)
            logger.info(
                "Successfully exported and acknowledged %d telemetry records via %s",
                batch_count,
                self.primary_exporter.__class__.__name__,
            )
            # Attempt spool backfill if a file fallback exporter is active
            if isinstance(self.fallback_exporter, FileExporter):
                self._attempt_spool_backfill()
            return

        logger.warning(
            "Primary export via %s failed for %d records.",
            self.primary_exporter.__class__.__name__,
            batch_count,
        )

        # Tier 2: Routing to fallback exporter (if configured)
        if self.fallback_exporter is not None:
            logger.info(
                "Attempting fallback export of %d records via %s",
                batch_count,
                self.fallback_exporter.__class__.__name__,
            )
            try:
                fallback_success = self.fallback_exporter.export(batch)
            except Exception as exc:
                logger.error("Fallback exporter failed: %s", exc, exc_info=True)
                fallback_success = False

            if fallback_success:
                self.buffer.ack(batch_count)
                logger.info(
                    "Persisted and acknowledged %d records via fallback exporter %s",
                    batch_count,
                    self.fallback_exporter.__class__.__name__,
                )
                return

        # Both primary and fallback failed: records remain in buffer for next cycle
        logger.warning(
            "Export unacknowledged. %d records retained at head of buffer for retry. Queue depth: %d",
            batch_count,
            len(self.buffer),
        )

    def _attempt_spool_backfill(self) -> None:
        """Atomically read and transmit previously spooled offline files in FIFO order."""
        if not isinstance(self.fallback_exporter, FileExporter):
            return

        try:
            spool_files = self.fallback_exporter.list_spool_files()
            for file_path in spool_files:
                records = self.fallback_exporter.read_spool_file(file_path)
                if records:
                    if self.primary_exporter.export(records):
                        self.fallback_exporter.delete_spool_file(file_path)
                        logger.info("Backfilled and deleted offline spool file: %s", file_path.name)
                    else:
                        logger.warning("Backfill aborted; primary exporter unreachable.")
                        break
        except Exception as exc:
            logger.debug("Spool backfill attempt encountered error: %s", exc)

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

            # Responsive shutdown wait
            if self._shutdown_event.wait(timeout=sleep_duration):
                break

        # Final queue flush upon shutdown
        logger.info("CollectionEngine shutdown signal recognized. Performing final queue flush...")
        self._transmit_cycle()

        # Resource cleanup
        if hasattr(self.primary_exporter, "close") and callable(self.primary_exporter.close):
            try:
                self.primary_exporter.close()
            except Exception as exc:
                logger.error("Error closing primary exporter: %s", exc)

        self.is_running = False
        logger.info("GreenOps CollectionEngine halted cleanly.")

    def stop(self) -> None:
        """Signal the engine to terminate gracefully."""
        logger.info("Stopping CollectionEngine...")
        self._shutdown_event.set()
