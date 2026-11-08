"""GreenOps Monitoring Memory Metrics Collector.

Extracts physical RAM and virtual swap memory allocations, utilization,
and capacity using psutil, returning a dictionary conforming to MemoryStats.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
except ImportError:
    from collectors.base import BaseCollector, safe_collector


class MemoryCollector(BaseCollector):
    """Collector for system memory and swap statistics."""

    def __init__(self) -> None:
        super().__init__(name="MemoryCollector")

    @safe_collector()
    def collect(self) -> Optional[Dict[str, Any]]:
        vmem = psutil.virtual_memory()
        total_bytes = int(max(0, vmem.total))
        available_bytes = int(max(0, vmem.available))
        used_bytes = int(max(0, vmem.used))
        usage_percent = float(max(0.0, min(100.0, vmem.percent)))

        swap_total_bytes = 0
        swap_used_bytes = 0
        swap_percent = 0.0
        try:
            swap = psutil.swap_memory()
            if swap:
                swap_total_bytes = int(max(0, swap.total))
                swap_used_bytes = int(max(0, swap.used))
                swap_percent = float(max(0.0, min(100.0, swap.percent)))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

        return {
            "total_bytes": total_bytes,
            "available_bytes": available_bytes,
            "used_bytes": used_bytes,
            "usage_percent": usage_percent,
            "swap_total_bytes": swap_total_bytes,
            "swap_used_bytes": swap_used_bytes,
            "swap_percent": swap_percent,
        }

