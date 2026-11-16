"""GreenOps Monitor Network Collector Module.

Stateful collector for network bandwidth consumption, adapter counters, and throughput calculations.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

try:
    from monitoring.collectors.network_collector import NetworkCollector as CanonicalNetworkCollector
    from monitoring.formatters.telemetry import NetworkInterfaceStats, NetworkStats
except ImportError:
    from collectors.network_collector import NetworkCollector as CanonicalNetworkCollector  # type: ignore[no-redef]
    from formatters.telemetry import NetworkInterfaceStats, NetworkStats  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitor.collectors.network")


class NetworkCollector:
    """Stateful collector for network bandwidth consumption and adapter counters."""

    def __init__(
        self,
        include_loopback: bool = False,
        excluded_interfaces: Optional[Sequence[str]] = None,
    ) -> None:
        """Initialize NetworkCollector.

        Args:
            include_loopback: Whether to include loopback pseudo-interfaces (default: False).
            excluded_interfaces: Optional sequence of interface names to ignore.
        """
        self.include_loopback = include_loopback
        self.excluded_interfaces = list(excluded_interfaces or [])
        self._canonical = CanonicalNetworkCollector(
            exclude_loopback=not include_loopback,
            excluded_interfaces=excluded_interfaces,
        )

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

    def collect_dict(self) -> Optional[Dict[str, Any]]:
        """Harvest network statistics and return as a standardized dictionary."""
        stats = self.collect()
        if not stats:
            return None

        interfaces_data: List[Dict[str, Any]] = []
        for iface in stats.interfaces:
            interfaces_data.append(
                {
                    "interface_name": iface.interface_name,
                    "bytes_sent": iface.bytes_sent,
                    "bytes_recv": iface.bytes_recv,
                    "packets_sent": iface.packets_sent,
                    "packets_recv": iface.packets_recv,
                    "upload_bytes_per_second": iface.tx_throughput_bps,
                    "download_bytes_per_second": iface.rx_throughput_bps,
                    "total_throughput_bytes_per_second": iface.total_throughput_bps,
                }
            )

        return {
            "bytes_sent": stats.bytes_sent,
            "bytes_recv": stats.bytes_recv,
            "packets_sent": stats.packets_sent,
            "packets_recv": stats.packets_recv,
            "upload_bytes_per_second": stats.tx_throughput_bps,
            "download_bytes_per_second": stats.rx_throughput_bps,
            "total_throughput_bytes_per_second": stats.total_throughput_bps,
            "interfaces": interfaces_data,
        }
