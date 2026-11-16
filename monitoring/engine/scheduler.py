"""GreenOps Monitoring Collection Scheduler and Execution Engine.

Orchestrates metric collection across all hardware extraction modules, manages the
in-memory buffer, and dispatches batches using two-phase commit acknowledgment to ensure
telemetry is never silently dropped on export failures.
"""

from __future__ import annotations

import logging
import platform
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.hardware_collector import HardwareCollector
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
    HardwareStats,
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
        export_format: str = "system",
    ) -> None:
        """Initialize the collection engine with collectors and exporters.

        In accordance with Architecture 2 reliability rules:
        - When primary_exporter_type is 'csv', HTTPExporter is NOT initialized,
          preventing socket allocations and WinError 10061 connection errors.
        - When primary_exporter_type is 'http', FileExporter is paired as fallback.
        """
        self.polling_interval: int = (
            polling_interval
            or getattr(settings, "monitoring_interval", None)
            or settings.polling_interval_seconds
        )
        self.batch_size: int = batch_size
        self.export_format: str = export_format.lower()
        self.server_id: str = (
            getattr(settings, "server_id", None) or settings.get_or_create_server_id()
        )
        self.hostname: str = socket.gethostname().strip() or platform.node().strip() or "localhost"
        self.os_family: str = "windows" if sys.platform.startswith("win") else "linux"

        # Initialize hardware metric collectors
        self.cpu_collector: CPUCollector = CPUCollector()
        self.memory_collector: MemoryCollector = MemoryCollector()
        self.disk_collector: DiskCollector = DiskCollector(
            excluded_mounts=getattr(settings, "disk_excluded_mountpoints", None)
        )
        self.network_collector: NetworkCollector = NetworkCollector(
            excluded_interfaces=getattr(settings, "network_excluded_interfaces", None)
        )
        self.hardware_collector: HardwareCollector = HardwareCollector(
            refresh_interval_seconds=getattr(settings, "hardware_refresh_interval", 3600)
        )

        # Configurable Prometheus & Node Exporter Scraper
        self.prometheus_collector: Optional[object] = None
        if getattr(settings, "prometheus_enabled", False) or settings.get_prometheus_targets():
            try:
                from monitoring.collectors.prometheus_collector import PrometheusCollector

                self.prometheus_collector = PrometheusCollector(
                    targets=settings.get_prometheus_targets()
                )
                logger.info(
                    "Wired PrometheusCollector with %d active scrape target(s).",
                    len(settings.get_prometheus_targets()),
                )
            except Exception as prom_init_exc:
                logger.warning("Failed to initialize PrometheusCollector: %s", prom_init_exc)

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

        # Internal Prometheus /metrics exposition server
        self.metrics_server: Optional[object] = None
        if getattr(settings, "metrics_server_enabled", False):
            try:
                from monitoring.services.metrics_server import PrometheusMetricsServer
                self.metrics_server = PrometheusMetricsServer(
                    host=getattr(settings, "metrics_server_host", "0.0.0.0"),
                    port=getattr(settings, "metrics_server_port", 9101),
                )
                self.metrics_server.start()
            except Exception as ms_exc:
                logger.warning("Failed to start internal Prometheus metrics server: %s", ms_exc)

    def _harvest_cycle(self) -> Optional[SystemTelemetryPayload]:
        """Harvest metrics from all collectors with safe fallbacks for missing sensors.

        Adheres strictly to the Zero Synthetic Fabrication invariant:
        When a collector fails or is disabled, its corresponding sub-model is set to None
        rather than fabricating misleading 0.0 or 0-byte readings.
        """
        if not getattr(settings, "collection_enabled", True):
            logger.debug("Collection disabled via configuration. Skipping harvest.")
            return None

        logger.debug("Starting telemetry harvest cycle for server_id=%s", self.server_id)

        # 4. CPU metrics
        cpu_data = (
            self.cpu_collector.collect()
            if getattr(settings, "collect_cpu", True)
            else None
        )
        # 5. Memory metrics
        memory_data = (
            self.memory_collector.collect()
            if getattr(settings, "collect_memory", True)
            else None
        )
        # 6. Disk metrics
        disk_data = (
            self.disk_collector.collect()
            if getattr(settings, "collect_disk", True)
            else None
        )
        # 7. Network metrics
        network_data = (
            self.network_collector.collect()
            if getattr(settings, "collect_network", True)
            else None
        )
        # 8. Cached hardware metadata
        hardware_data = (
            self.hardware_collector.collect()
            if getattr(settings, "collect_hardware", True)
            else None
        )

        # Build models safely without fabricating synthetic zeroes
        cpu_model: Optional[CPUStats] = None
        if cpu_data:
            try:
                cpu_model = CPUStats(**cpu_data)
            except Exception as exc:
                logger.warning("CPU model validation failure: %s", exc)

        memory_model: Optional[MemoryStats] = None
        if memory_data:
            try:
                memory_model = MemoryStats(**memory_data)
            except Exception as exc:
                logger.warning("Memory model validation failure: %s", exc)

        disk_model: Optional[DiskStats] = None
        if disk_data:
            try:
                disk_model = DiskStats(**disk_data)
            except Exception as exc:
                logger.warning("Disk model validation failure: %s", exc)

        network_model: Optional[NetworkStats] = None
        if network_data:
            try:
                network_model = NetworkStats(**network_data)
            except Exception as exc:
                logger.warning("Network model validation failure: %s", exc)

        hardware_model: Optional[HardwareStats] = None
        if hardware_data:
            try:
                hardware_model = HardwareStats(**hardware_data)
            except Exception as exc:
                logger.warning("Hardware model validation failure: %s", exc)

        try:
            # 9 & 10. Build unified telemetry sample with provenance & validate
            payload = SystemTelemetryPayload(
                server_id=self.server_id,
                timestamp_utc=datetime.now(timezone.utc),
                hostname=self.hostname,
                operating_system=self.os_family,
                collection_interval_seconds=self.polling_interval,
                source="on_prem",
                cpu=cpu_model,
                memory=memory_model,
                disk=disk_model,
                network=network_model,
                hardware=hardware_model,
            )
            # 11. Send sample to buffer
            self.buffer.push(payload)
            logger.debug("Buffered telemetry payload (sample_id=%s). Queue depth: %d", payload.sample_id, len(self.buffer))
        except Exception as exc:
            logger.error("Failed to construct or enqueue telemetry payload: %s", exc, exc_info=True)
            payload = None

        # 12. Harvest configured Prometheus & Node Exporter targets
        if self.prometheus_collector is not None:
            try:
                prom_results = self.prometheus_collector.run()
                for prom_res in prom_results:
                    if prom_res.status == "success":
                        mapped = (
                            self.prometheus_collector.get_last_mapped_result(prom_res.resource_id)
                            if hasattr(self.prometheus_collector, "get_last_mapped_result")
                            else None
                        )
                        target = (
                            self.prometheus_collector.get_target(prom_res.resource_id)
                            if hasattr(self.prometheus_collector, "get_target")
                            else None
                        )
                        target_hostname = (
                            getattr(target, "hostname", None)
                            or (mapped.hardware.hostname if mapped and mapped.hardware and mapped.hardware.hostname else None)
                            or prom_res.resource_id
                        )
                        prom_payload = SystemTelemetryPayload(
                            server_id=prom_res.resource_id,
                            timestamp_utc=prom_res.collected_at or datetime.now(timezone.utc),
                            hostname=target_hostname,
                            operating_system=getattr(target, "operating_system", "linux"),
                            collection_interval_seconds=getattr(target, "scrape_interval_seconds", self.polling_interval),
                            source=prom_res.source or "remote",
                            cpu=mapped.cpu if mapped else None,
                            memory=mapped.memory if mapped else None,
                            disk=mapped.disk if mapped else None,
                            network=mapped.network if mapped else None,
                            hardware=mapped.hardware if mapped else None,
                        )
                        self.buffer.push(prom_payload)
                        logger.debug(
                            "Buffered Prometheus telemetry payload for %s (sample_id=%s). Queue depth: %d",
                            prom_res.resource_id,
                            prom_payload.sample_id,
                            len(self.buffer),
                        )
            except Exception as prom_harvest_exc:
                logger.warning("Prometheus harvest cycle encountered error: %s", prom_harvest_exc)

        # Update internal Prometheus metrics server cache
        if self.metrics_server is not None and hasattr(self.metrics_server, "update_sample"):
            try:
                self.metrics_server.update_sample(payload, buffer_depth=len(self.buffer))
            except Exception as upd_exc:
                logger.debug("Metrics server sample update: %s", upd_exc)

        return payload

    def normalize_batch(
        self,
        batch: Sequence[Any],
        target_format: Optional[str] = None,
    ) -> List[Any]:
        """Normalize a batch of telemetry records according to target_format.

        Supports:
        - 'common': Converts records to CommonTelemetryPayload.
        - 'normalized': Converts records to NormalizedTelemetry via TelemetryNormalizer.
        - 'system' (default): Retains native SystemTelemetryPayload.
        """
        fmt = (target_format or self.export_format).lower()
        if fmt == "common":
            return [
                p.to_common_payload() if hasattr(p, "to_common_payload") else p
                for p in batch
            ]
        elif fmt == "normalized":
            from monitoring.formatters.normalizer import TelemetryNormalizer
            normalizer = TelemetryNormalizer()
            normalized: List[Any] = []
            for p in batch:
                if isinstance(p, SystemTelemetryPayload):
                    normalized.append(normalizer.normalize_on_prem(p))
                else:
                    normalized.append(p)
            return normalized
        return list(batch)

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
        export_payloads = self.normalize_batch(batch)

        logger.debug(
            "Dispatching %d telemetry records to %s (format=%s)",
            batch_count,
            self.primary_exporter.__class__.__name__,
            self.export_format,
        )

        try:
            success = self.primary_exporter.export(export_payloads)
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
            try:
                fallback_success = self.fallback_exporter.export(export_payloads)
                if fallback_success:
                    self.buffer.ack(batch_count)
                    logger.info(
                        "Fallback export succeeded via %s for %d records; buffer acknowledged.",
                        self.fallback_exporter.__class__.__name__,
                        batch_count,
                    )
                    return
                else:
                    logger.error(
                        "Fallback export via %s also failed for %d records.",
                        self.fallback_exporter.__class__.__name__,
                        batch_count,
                    )
            except Exception as fb_exc:
                logger.error(
                    "Unhandled exception in fallback exporter %s: %s",
                    self.fallback_exporter.__class__.__name__,
                    fb_exc,
                    exc_info=True,
                )

        # Invariant Preserved: Records remain buffered for retry on the next interval
        logger.info(
            "Retaining %d unacknowledged telemetry records in memory buffer for next delivery retry.",
            batch_count,
        )

    def _attempt_spool_backfill(self) -> None:
        """Read and drain offline spool files back into the primary exporter."""
        if not isinstance(self.fallback_exporter, FileExporter):
            return

        try:
            spooled_batches = self.fallback_exporter.read_spooled_records(batch_size=self.batch_size)
            if not spooled_batches:
                return

            logger.info("Found %d spooled records from offline periods. Attempting backfill...", len(spooled_batches))
            success = self.primary_exporter.export(spooled_batches)
            if success:
                self.fallback_exporter.purge_acknowledged_spool()
                logger.info("Successfully drained and backfilled %d spooled records.", len(spooled_batches))
        except Exception as exc:
            logger.warning("Spool backfill attempt encountered error: %s", exc)

    def run(self) -> None:
        """Execute the primary time-drift-compensated polling and delivery loop."""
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

            # Periodic WAL log compaction for flash-constrained edge targets
            try:
                from monitoring.storage.outbox import SQLiteOutbox
                outbox = SQLiteOutbox()
                outbox.checkpoint_wal("PASSIVE")
            except Exception as wal_exc:
                logger.debug("Idle WAL checkpoint pass: %s", wal_exc)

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

    def run_once(self) -> Optional[SystemTelemetryPayload]:
        """Execute a single collection harvest and export cycle and return the payload."""
        logger.info("Executing single collection harvest and export cycle...")
        payload = self._harvest_cycle()
        self._transmit_cycle()
        # Update internal Prometheus metrics server cache
        if self.metrics_server is not None and hasattr(self.metrics_server, "update_sample"):
            try:
                self.metrics_server.update_sample(payload, buffer_depth=len(self.buffer))
            except Exception as upd_exc:
                logger.debug("Metrics server sample update: %s", upd_exc)

        return payload

    def stop(self) -> None:
        """Signal the engine to terminate gracefully."""
        logger.info("Stopping CollectionEngine...")
        self._shutdown_event.set()
        if self.metrics_server is not None and hasattr(self.metrics_server, "stop"):
            try:
                self.metrics_server.stop()
            except Exception as ms_stop_exc:
                logger.debug("Metrics server stop: %s", ms_stop_exc)
