"""GreenOps Monitor CPU Collector Module.

Delegates hardware sampling to the canonical `monitoring.collectors.cpu_collector.CPUCollector`.
"""

from __future__ import annotations

import logging
from typing import Optional

try:
    from monitoring.collectors.cpu_collector import CPUCollector as CanonicalCPUCollector
    from monitoring.formatters.telemetry import CPUStats
except ImportError:
    from collectors.cpu_collector import CPUCollector as CanonicalCPUCollector  # type: ignore[no-redef]
    from formatters.telemetry import CPUStats  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitor.collectors.cpu")


class CPUCollector:
    """Collector for system-wide CPU utilization, topology, and operational clock speed."""

    def __init__(self) -> None:
        self._canonical = CanonicalCPUCollector()

    def collect(self) -> Optional[CPUStats]:
        """Harvest CPU telemetry using the canonical Architecture 2 collector.

        Returns:
            Optional[CPUStats]: Validated CPU statistics or None on operational failure.
        """
        try:
            raw = self._canonical.collect()
            if not raw:
                return None
            return CPUStats(
                usage_percent=raw.get("usage_percent", 0.0),
                logical_cores=raw.get("logical_cores"),
                physical_cores=raw.get("physical_cores"),
                frequency_mhz=raw.get("frequency_mhz"),
            )
        except Exception as exc:
            logger.error(f"CPU collection failure: {exc}", exc_info=True)
            return None

    def collect_dict(self) -> Optional[dict]:
        """Harvest CPU telemetry and return as a standardized dictionary."""
        stats = self.collect()
        if not stats:
            return None
        return {
            "utilization_percent": stats.usage_percent,
            "physical_cores": stats.physical_cores,
            "logical_cores": stats.logical_cores,
            "frequency_mhz": stats.frequency_mhz,
        }
