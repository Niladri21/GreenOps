"""GreenOps Monitoring Memory Metrics Collector.

Extracts physical RAM and virtual swap memory allocations, utilization,
and capacity using psutil, conforming to the unified BaseCollector contract
and MemoryStats schema.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import DiscoveredResource, MemoryStats
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import DiscoveredResource, MemoryStats  # type: ignore[no-redef]


class MemoryCollector(BaseCollector):
    """Collector for host memory and swap statistics."""

    def __init__(self) -> None:
        """Initialize MemoryCollector with MemoryStats schema model."""
        super().__init__(
            name="MemoryCollector",
            source="on_prem",
            provider="local",
            schema_model=MemoryStats,
        )

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Extract memory telemetry metrics for the local host or discovered resource.

        Args:
            resource: Optional target resource specification (defaults to local host).

        Returns:
            Optional[Dict[str, Any]]: Metrics dictionary conforming to MemoryStats.
        """
        # Virtual physical RAM
        vmem = psutil.virtual_memory()
        total_bytes = int(max(0, vmem.total))
        available_bytes = int(max(0, vmem.available))
        used_bytes = int(max(0, vmem.used))
        usage_percent = float(max(0.0, min(100.0, vmem.percent)))

        # Swap memory: preserve None when unavailable/unqueryable rather than fabricating 0
        swap_total_bytes: Optional[int] = None
        swap_used_bytes: Optional[int] = None
        swap_percent: Optional[float] = None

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
