"""GreenOps Monitoring CPU Metrics Collector.

Extracts system-wide and per-core processor utilization, frequency, and core counts
using psutil, returning a dictionary conforming to CPUStats.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
except ImportError:
    from collectors.base import BaseCollector, safe_collector


class CPUCollector(BaseCollector):
    """Collector for CPU metrics including utilization, cores, and frequency."""

    def __init__(self) -> None:
        super().__init__(name="CPUCollector")
        try:
            psutil.cpu_percent(interval=None)
            psutil.cpu_percent(interval=None, percpu=True)
        except (psutil.Error, OSError, PermissionError, RuntimeError):
            pass

    @safe_collector()
    def collect(self) -> Optional[Dict[str, Any]]:
        raw_usage = psutil.cpu_percent(interval=None)
        usage_percent = float(max(0.0, min(100.0, raw_usage)))

        raw_per_cpu: List[float] = psutil.cpu_percent(interval=None, percpu=True)
        per_cpu_percent = [float(max(0.0, min(100.0, p))) for p in raw_per_cpu]

        logical_cores: Optional[int] = psutil.cpu_count(logical=True)
        physical_cores: Optional[int] = psutil.cpu_count(logical=False)

        frequency_mhz: Optional[float] = None
        try:
            freq_info = psutil.cpu_freq()
            if freq_info and freq_info.current:
                frequency_mhz = float(max(0.0, freq_info.current))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            frequency_mhz = None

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
        }

