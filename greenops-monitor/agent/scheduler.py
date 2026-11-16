"""GreenOps Monitor Agent Scheduler Module."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

try:
    from agent.config import MonitoringConfig, config as default_config
    from backend.client import BackendClient
    from collectors.cpu import CPUCollector
    from collectors.disk import DiskCollector
    from collectors.memory import MemoryCollector
    from collectors.network import NetworkCollector
    from collectors.system import SystemCollector
    from core.models import TelemetryPayload
    from storage.csv_export import CSVExporter
    from storage.local_queue import LocalQueue
except ImportError:
    from greenops_monitor.agent.config import MonitoringConfig, config as default_config  # type: ignore
    from greenops_monitor.backend.client import BackendClient  # type: ignore
    from greenops_monitor.collectors.cpu import CPUCollector  # type: ignore
    from greenops_monitor.collectors.disk import DiskCollector  # type: ignore
    from greenops_monitor.collectors.memory import MemoryCollector  # type: ignore
    from greenops_monitor.collectors.network import NetworkCollector  # type: ignore
    from greenops_monitor.collectors.system import SystemCollector  # type: ignore
    from greenops_monitor.core.models import TelemetryPayload  # type: ignore
    from greenops_monitor.storage.csv_export import CSVExporter  # type: ignore
    from greenops_monitor.storage.local_queue import LocalQueue  # type: ignore

logger = logging.getLogger("greenops.monitor.agent.scheduler")


class MonitoringScheduler:
    """Orchestrates periodic infrastructure metric collection, local queuing, and backend delivery.
    
    Operates a monotonic clock-aligned collection loop ensuring consistent interval timing
    without cumulative clock drift.
    """

    def __init__(
        self,
        config: Optional[MonitoringConfig] = None,
        cpu_collector: Optional[CPUCollector] = None,
        memory_collector: Optional[MemoryCollector] = None,
        disk_collector: Optional[DiskCollector] = None,
        network_collector: Optional[NetworkCollector] = None,
        system_collector: Optional[SystemCollector] = None,
        queue: Optional[LocalQueue] = None,
        csv_exporter: Optional[CSVExporter] = None,
        backend_client: Optional[BackendClient] = None,
    ) -> None:
        self.config = config or default_config
        self.interval = self.config.monitoring_interval

        # Metric Collectors
        self.cpu_collector = cpu_collector or CPUCollector()
        self.memory_collector = memory_collector or MemoryCollector()
        self.disk_collector = disk_collector or DiskCollector()
        self.network_collector = network_collector or NetworkCollector()
        self.system_collector = system_collector or SystemCollector(explicit_server_id=self.config.server_id)

        # Storage & Outbox
        self.queue = queue or LocalQueue(db_path=self.config.database_path)
        self.csv_exporter = csv_exporter or CSVExporter(export_path=self.config.csv_export_path)

        # Central Backend Client
        self.backend_client = backend_client or BackendClient(
            base_url=self.config.backend_url,
            api_key=self.config.api_key,
            timeout=self.config.request_timeout,
            max_retries=self.config.max_retries,
        )

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def collect_once(self) -> Optional[TelemetryPayload]:
        """Perform a single collection cycle, enqueue to storage, and flush pending outbox items.

        Returns:
            Optional[TelemetryPayload]: Collected payload or None if collection failed.
        """
        try:
            # 1. Harvest telemetry from all subsystems
            cpu_stats = self.cpu_collector.collect()
            memory_stats = self.memory_collector.collect()
            disk_stats = self.disk_collector.collect()
            network_stats = self.network_collector.collect()
            system_stats = self.system_collector.collect()

            # 2. Build verified telemetry payload
            payload = TelemetryPayload(
                server_id=self.system_collector.server_id,
                collection_interval_seconds=self.interval,
                cpu=cpu_stats,
                memory=memory_stats,
                disk=disk_stats,
                network=network_stats,
                system=system_stats,
            )

            # 3. Append to historical CSV export
            try:
                self.csv_exporter.append(payload)
            except Exception as csv_err:
                logger.error(f"Failed to append sample to CSV: {csv_err}")

            # 4. Enqueue into durable SQLite local outbox
            self.queue.enqueue(payload)

            # 5. Flush pending batch from queue to backend
            self.flush_outbox()

            return payload
        except Exception as exc:
            logger.error(f"Error during collection cycle: {exc}", exc_info=True)
            return None

    def flush_outbox(self) -> int:
        """Attempt to transmit queued payloads to the backend and acknowledge them.

        Returns:
            int: Number of items successfully acknowledged.
        """
        if not self.backend_client.is_configured:
            return 0

        claimed = self.queue.claim_batch(limit=self.config.batch_size)
        if not claimed:
            return 0

        row_ids = [item[0] for item in claimed]
        payloads = [item[1] for item in claimed]

        success = self.backend_client.send_batch(payloads)
        if success:
            acked = self.queue.acknowledge(row_ids)
            logger.info(f"Acknowledged {acked} telemetry records from local queue.")
            return acked
        else:
            self.queue.rollback(row_ids)
            logger.warning(f"Backend transmission failed; rolled back {len(row_ids)} items to pending.")
            return 0

    def run(self) -> None:
        """Execute continuous monotonic monitoring loop until stopped."""
        logger.info(
            f"Starting GreenOps Monitor scheduler loop (Interval: {self.interval}s, Host: {self.system_collector.hostname})."
        )
        self._stop_event.clear()

        next_tick = time.monotonic()
        while not self._stop_event.is_set():
            cycle_start = time.monotonic()
            self.collect_once()

            # Calculate drift-compensated sleep duration
            next_tick += self.interval
            sleep_duration = max(0.0, next_tick - time.monotonic())

            # Check if cycle overran interval
            if sleep_duration == 0.0:
                logger.warning(
                    f"Collection cycle duration ({time.monotonic() - cycle_start:.2f}s) exceeded configured interval ({self.interval}s)."
                )
                next_tick = time.monotonic()

            # Periodic WAL log compaction for flash-constrained edge nodes
            try:
                self.queue.checkpoint_wal("PASSIVE")
            except Exception as wal_exc:
                logger.debug("Idle WAL checkpoint pass: %s", wal_exc)

            self._stop_event.wait(timeout=sleep_duration)

        logger.info("GreenOps Monitor scheduler loop terminated.")

    def start(self) -> None:
        """Start scheduler execution in a background daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            logger.warning("Scheduler thread is already active.")
            return

        self._thread = threading.Thread(target=self.run, name="GreenOpsSchedulerThread", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Signal scheduler to gracefully shut down."""
        logger.info("Signaling GreenOps Monitor scheduler to stop.")
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
