"""GreenOps Monitor Disk Collector Module.

Delegates filesystem storage sampling to `monitoring.collectors.disk_collector.DiskCollector`.
"""

from __future__ import annotations

import logging
from typing import Optional

try:
    from monitoring.collectors.disk_collector import DiskCollector as CanonicalDiskCollector
    from monitoring.formatters.telemetry import DiskPartitionStats, DiskStats
except ImportError:
    from collectors.disk_collector import DiskCollector as CanonicalDiskCollector  # type: ignore[no-redef]
    from formatters.telemetry import DiskPartitionStats, DiskStats  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitor.collectors.disk")


class DiskCollector:
    """Collector for multi-partition filesystem storage capacities."""

    def __init__(self, primary_mount: Optional[str] = None) -> None:
        self._canonical = CanonicalDiskCollector(mount_point=primary_mount)
        self.primary_mount: str = self._canonical.mount_point

    def collect(self) -> Optional[DiskStats]:
        """Harvest disk capacity metrics using the canonical DiskCollector.

        Returns:
            Optional[DiskStats]: Validated storage metrics or None on operational failure.
        """
        try:
            raw = self._canonical.collect()
            if not raw:
                return None
            return DiskStats(**raw)
        except Exception as exc:
            logger.error(f"Disk collection failure: {exc}", exc_info=True)
            return None

    def collect_dict(self) -> Optional[dict]:
        """Harvest primary disk capacity telemetry and return as a standardized dictionary."""
        stats = self.collect()
        if not stats:
            return None
        return {
            "total_bytes": stats.total_bytes,
            "used_bytes": stats.used_bytes,
            "free_bytes": stats.free_bytes,
            "utilization_percent": stats.usage_percent,
            "mount_point": stats.mount_point,
        }
