"""GreenOps Monitor Memory Collector Module.

Delegates physical memory sampling to `monitoring.collectors.memory_collector.MemoryCollector`.
"""

from __future__ import annotations

import logging
from typing import Optional

try:
    from monitoring.collectors.memory_collector import MemoryCollector as CanonicalMemoryCollector
    from monitoring.formatters.telemetry import MemoryStats
except ImportError:
    from collectors.memory_collector import MemoryCollector as CanonicalMemoryCollector  # type: ignore[no-redef]
    from formatters.telemetry import MemoryStats  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitor.collectors.memory")


class MemoryCollector:
    """Collector for physical host memory distribution and consumption."""

    def __init__(self) -> None:
        self._canonical = CanonicalMemoryCollector()

    def collect(self) -> Optional[MemoryStats]:
        """Harvest physical RAM metrics using the canonical MemoryCollector.

        Returns:
            Optional[MemoryStats]: Validated memory metrics or None on operational failure.
        """
        try:
            raw = self._canonical.collect()
            if not raw:
                return None
            return MemoryStats(
                total_bytes=raw["total_bytes"],
                used_bytes=raw["used_bytes"],
                available_bytes=raw["available_bytes"],
                usage_percent=raw["usage_percent"],
            )
        except Exception as exc:
            logger.error(f"Memory collection failure: {exc}", exc_info=True)
            return None

    def collect_dict(self) -> Optional[dict]:
        """Harvest physical RAM telemetry and return as a standardized dictionary."""
        stats = self.collect()
        if not stats:
            return None
        return {
            "total_bytes": stats.total_bytes,
            "used_bytes": stats.used_bytes,
            "available_bytes": stats.available_bytes,
            "utilization_percent": stats.usage_percent,
        }
