"""GreenOps Infrastructure Monitoring Agent Orchestrator.

High-level agent controller managing lifecycle, configurable continuous sampling,
pre-flight sensor health verification, thread-safe state tracking, and
telemetry dispatch to the GreenOps backend.
"""

from __future__ import annotations

import logging
import platform
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import FrameType
from typing import Any, Dict, List, Optional

from monitoring.config.settings import settings
from monitoring.engine.scheduler import CollectionEngine
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.agent")


class AgentState(str, Enum):
    """Lifecycle operational state of the monitoring agent."""

    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    ERROR = "ERROR"


class MonitoringAgent:
    """Enterprise-grade infrastructure monitoring agent controller."""

    def __init__(
        self,
        interval_seconds: Optional[int] = None,
        engine: Optional[CollectionEngine] = None,
    ) -> None:
        """Initialize monitoring agent with configurable sampling frequency.

        Args:
            interval_seconds: Polling frequency in seconds (default: 5s, or settings override).
            engine: Optional custom CollectionEngine instance for testing or DI.
        """
        # Default sampling interval: 5 seconds if not explicitly set
        self.interval_seconds: int = max(
            1,
            interval_seconds
            or getattr(settings, "monitoring_interval", None)
            or getattr(settings, "polling_interval_seconds", None)
            or 5,
        )

        self.engine: CollectionEngine = engine or CollectionEngine(
            polling_interval=self.interval_seconds
        )
        self.server_id: str = self.engine.server_id
        self.agent_version: str = getattr(settings, "agent_version", "1.0.0")
        self.hostname: str = socket.gethostname().strip() or platform.node().strip() or "localhost"

        # Thread synchronization and state management
        self._state: AgentState = AgentState.STOPPED
        self._lock: threading.Lock = threading.Lock()
        self._worker_thread: Optional[threading.Thread] = None
        self._shutdown_event: threading.Event = threading.Event()

        # Telemetry runtime statistics
        self._start_time: Optional[float] = None
        self._total_cycles: int = 0
        self._successful_cycles: int = 0
        self._failed_cycles: int = 0
        self._last_harvest_time: Optional[datetime] = None
        self._last_error: Optional[str] = None

    @property
    def state(self) -> AgentState:
        """Return the current operational lifecycle state."""
        with self._lock:
            return self._state

    @property
    def is_running(self) -> bool:
        """Check whether the agent's monitoring loop is active."""
        with self._lock:
            return self._state == AgentState.RUNNING

    @property
    def uptime_seconds(self) -> float:
        """Return agent uptime in seconds."""
        if self._start_time is None or self._state != AgentState.RUNNING:
            return 0.0
        return max(0.0, time.monotonic() - self._start_time)

    def health_check(self) -> Dict[str, Any]:
        """Perform a pre-flight diagnostics check across all hardware sensors.

        Returns:
            Dict[str, Any]: Comprehensive health report per collector subsystem.
        """
        checks: Dict[str, Dict[str, Any]] = {}
        overall_healthy = True

        collectors = [
            ("cpu", self.engine.cpu_collector),
            ("memory", self.engine.memory_collector),
            ("disk", self.engine.disk_collector),
            ("network", self.engine.network_collector),
            ("hardware", self.engine.hardware_collector),
        ]

        for name, collector in collectors:
            start_t = time.monotonic()
            try:
                res = collector.collect()
                elapsed_ms = (time.monotonic() - start_t) * 1000
                if res is not None:
                    checks[name] = {
                        "status": "healthy",
                        "latency_ms": round(elapsed_ms, 2),
                        "metrics_extracted": len(res),
                    }
                else:
                    checks[name] = {
                        "status": "degraded",
                        "latency_ms": round(elapsed_ms, 2),
                        "message": "Sensor returned empty telemetry.",
                    }
                    overall_healthy = False
            except Exception as exc:
                elapsed_ms = (time.monotonic() - start_t) * 1000
                checks[name] = {
                    "status": "unhealthy",
                    "latency_ms": round(elapsed_ms, 2),
                    "error": str(exc),
                }
                overall_healthy = False

        return {
            "agent_id": self.server_id,
            "hostname": self.hostname,
            "status": "healthy" if overall_healthy else "degraded",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "subsystems": checks,
        }

    def collect_once(self) -> Optional[SystemTelemetryPayload]:
        """Execute a single telemetry harvest cycle without entering a background loop.

        Returns:
            Optional[SystemTelemetryPayload]: Captured snapshot or None on failure.
        """
        cycle_start = time.monotonic()
        try:
            payload = self.engine._harvest_cycle()
            self._total_cycles += 1
            if payload is not None:
                self._successful_cycles += 1
                self._last_harvest_time = payload.timestamp_utc
            else:
                self._failed_cycles += 1
            return payload
        except Exception as exc:
            self._failed_cycles += 1
            self._last_error = str(exc)
            logger.error("Single harvest cycle encountered fault: %s", exc, exc_info=True)
            return None

    def _run_loop(self) -> None:
        """Internal execution loop with drift-compensated monotonic sleep."""
        with self._lock:
            self._state = AgentState.RUNNING
            self._start_time = time.monotonic()

        logger.info(
            "MonitoringAgent loop active (agent_id=%s, interval=%ds, exporter=%s)",
            self.server_id,
            self.interval_seconds,
            self.engine.primary_exporter.__class__.__name__,
        )

        while not self._shutdown_event.is_set():
            cycle_start = time.monotonic()

            try:
                # 1. Harvest metrics
                self.engine._harvest_cycle()
                self._total_cycles += 1
                self._successful_cycles += 1
                self._last_harvest_time = datetime.now(timezone.utc)

                # 2. Transmit queued batches
                self.engine._transmit_cycle()
            except Exception as exc:
                self._failed_cycles += 1
                self._last_error = str(exc)
                logger.error("Error during agent harvest/transmit cycle: %s", exc, exc_info=True)

            # 3. Drift compensation with 0.5s safety floor
            elapsed = time.monotonic() - cycle_start
            sleep_time = max(0.5, self.interval_seconds - elapsed)

            if self._shutdown_event.wait(timeout=sleep_time):
                break

        # Flush queue upon shutdown
        logger.info("MonitoringAgent shutdown requested. Performing final queue drain...")
        try:
            self.engine._transmit_cycle()
        except Exception as drain_exc:
            logger.warning("Error during final queue flush: %s", drain_exc)

        with self._lock:
            self._state = AgentState.STOPPED

        logger.info("MonitoringAgent loop terminated cleanly.")

    def start(self, background: bool = False) -> None:
        """Start the continuous monitoring agent loop.

        Args:
            background: If True, executes in a background thread; otherwise blocks until stopped.
        """
        with self._lock:
            if self._state == AgentState.RUNNING:
                logger.warning("MonitoringAgent is already running.")
                return

            self._state = AgentState.STARTING
            self._shutdown_event.clear()

        if background:
            self._worker_thread = threading.Thread(
                target=self._run_loop,
                name="GreenOpsMonitoringAgentThread",
                daemon=True,
            )
            self._worker_thread.start()
            # Brief yield to let state transition to RUNNING
            time.sleep(0.05)
        else:
            self._run_loop()

    def stop(self, timeout: float = 5.0) -> None:
        """Signal the agent loop to stop and wait for completion.

        Args:
            timeout: Maximum seconds to wait for worker thread termination.
        """
        with self._lock:
            if self._state == AgentState.STOPPED:
                return

        logger.info("Signaling MonitoringAgent to stop...")
        self._shutdown_event.set()
        self.engine.stop()

        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=timeout)
            self._worker_thread = None

        with self._lock:
            self._state = AgentState.STOPPED

    def get_status(self) -> Dict[str, Any]:
        """Return runtime telemetry status and diagnostic metrics.

        Returns:
            Dict[str, Any]: Current operational metrics and agent metadata.
        """
        return {
            "agent_id": self.server_id,
            "agent_version": self.agent_version,
            "hostname": self.hostname,
            "operating_system": self.engine.os_family,
            "state": self.state.value,
            "sampling_interval_seconds": self.interval_seconds,
            "uptime_seconds": round(self.uptime_seconds, 2),
            "total_cycles": self._total_cycles,
            "successful_cycles": self._successful_cycles,
            "failed_cycles": self._failed_cycles,
            "buffer_depth": len(self.engine.buffer),
            "last_harvest_time": (
                self._last_harvest_time.isoformat() if self._last_harvest_time else None
            ),
            "last_error": self._last_error,
            "primary_exporter": self.engine.primary_exporter.__class__.__name__,
        }

