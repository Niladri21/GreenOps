"""GreenOps Monitoring CPU Metrics Collector.

Extracts system-wide and per-core processor utilization, frequency, core counts,
and instruction set architecture using psutil and platform, conforming to the
unified BaseCollector contract and CPUStats schema.
"""

from __future__ import annotations

import platform
import time
from typing import Any, Dict, List, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import CPUStats, DiscoveredResource
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import CPUStats, DiscoveredResource  # type: ignore[no-redef]


class CPUCollector(BaseCollector):
    """Collector for host CPU metrics including utilization, cores, frequency, and architecture."""

    def __init__(self) -> None:
        """Initialize CPUCollector with CPUStats schema model, warm up sensors, and resolve architecture."""
        super().__init__(
            name="CPUCollector",
            source="on_prem",
            provider="local",
            schema_model=CPUStats,
        )
        self.architecture: Optional[str] = platform.machine() or None
        self._initialized: bool = False
        self._last_sample_time: float = time.monotonic()
        self._first_collect: bool = True

        # Warm-up call so interval=None non-blocking reads are properly calibrated
        # against a prior system CPU times baseline without blocking the scheduler.
        try:
            psutil.cpu_percent(interval=None)
            psutil.cpu_percent(interval=None, percpu=True)
            self._initialized = True
        except (psutil.Error, OSError, PermissionError, RuntimeError):
            pass

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Extract CPU telemetry metrics for the local host or discovered resource.

        Args:
            resource: Optional target resource specification (defaults to local host).

        Returns:
            Optional[Dict[str, Any]]: Metrics dictionary conforming to CPUStats.
        """
        now = time.monotonic()
        elapsed = now - self._last_sample_time
        # Calibrate initial measurement if collected within < 100ms of initialization
        # so an uninitialized baseline is never recorded as a genuine zero reading.
        # Scheduled cycles (e.g. 60s) remain completely non-blocking (interval=None).
        sample_interval = 0.1 if (self._first_collect and elapsed < 0.1) else None
        self._first_collect = False
        self._last_sample_time = now

        # CPU percentage (bounded between 0.0 and 100.0)
        raw_usage = psutil.cpu_percent(interval=sample_interval)
        usage_percent = float(max(0.0, min(100.0, raw_usage)))

        raw_per_cpu: List[float] = psutil.cpu_percent(interval=sample_interval, percpu=True)
        per_cpu_percent = [float(max(0.0, min(100.0, p))) for p in raw_per_cpu]

        logical_cores: Optional[int] = psutil.cpu_count(logical=True)
        physical_cores: Optional[int] = psutil.cpu_count(logical=False)

        # CPU Frequency (current clock speed in MHz)
        frequency_mhz: Optional[float] = None
        try:
            freq_info = psutil.cpu_freq()
            if freq_info and freq_info.current:
                frequency_mhz = float(max(0.0, freq_info.current))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            frequency_mhz = None

        # System switches and interrupts
        context_switches: Optional[int] = None
        interrupts: Optional[int] = None
        try:
            stats = psutil.cpu_stats()
            if stats:
                context_switches = int(stats.ctx_switches)
                interrupts = int(stats.interrupts)
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

        return {
            "usage_percent": usage_percent,
            "per_cpu_percent": per_cpu_percent,
            "logical_cores": logical_cores,
            "physical_cores": physical_cores,
            "frequency_mhz": frequency_mhz,
            "context_switches": context_switches,
            "interrupts": interrupts,
            "architecture": self.architecture,
        }
