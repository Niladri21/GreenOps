"""GreenOps Monitor Network Collector Module.

Delegates network throughput sampling to `monitoring.collectors.network_collector.NetworkCollector`.
"""

from __future__ import annotations

import logging
from typing import Optional

try:
    from monitoring.collectors.network_collector import NetworkCollector as CanonicalNetworkCollector
    from monitoring.formatters.telemetry import NetworkInterfaceStats, NetworkStats
except ImportError:
    from collectors.network_collector import NetworkCollector as CanonicalNetworkCollector  # type: ignore[no-redef]
    from formatters.telemetry import NetworkInterfaceStats, NetworkStats  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitor.collectors.network")


class NetworkCollector:
    """Stateful collector for network bandwidth consumption and adapter counters."""

    def __init__(self, include_loopback: bool = False) -> None:
        self.include_loopback = include_loopback
        self._canonical = CanonicalNetworkCollector(exclude_loopback=not include_loopback)

    def collect(self) -> Optional[NetworkStats]:
        """Harvest network metrics using the canonical NetworkCollector.

        Returns:
            Optional[NetworkStats]: Validated network metrics or None on operational failure.
        """
        try:
            raw = self._canonical.collect()
            if not raw:
                return None
            return NetworkStats(**raw)
        except Exception as exc:
            logger.error(f"Network collection failure: {exc}", exc_info=True)
            return None
