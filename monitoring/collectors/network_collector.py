"""GreenOps Monitoring Network Metrics Collector.

Stateful collector that extracts per-interface network counters and computes
real-time transmission (upload), reception (download), and total throughput
in bytes per second (bps) using monotonic temporal deltas, conforming to the
unified BaseCollector contract and NetworkStats schema.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Sequence, Set

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import (
        DiscoveredResource,
        NetworkInterfaceStats,
        NetworkStats,
    )
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        DiscoveredResource,
        NetworkInterfaceStats,
        NetworkStats,
    )

logger = logging.getLogger("greenops.monitoring.collectors.NetworkCollector")


class NetworkCollector(BaseCollector):
    """Stateful collector for multi-interface network traffic throughput and packet metrics."""

    def __init__(
        self,
        exclude_loopback: bool = True,
        excluded_interfaces: Optional[Sequence[str]] = None,
    ) -> None:
        """Initialize NetworkCollector with baseline counters and interface filters.

        Args:
            exclude_loopback: Whether to filter out loopback pseudo-interfaces (default: True).
            excluded_interfaces: Optional list of explicit network interface names to ignore.
        """
        super().__init__(
            name="NetworkCollector",
            source="on_prem",
            provider="local",
            schema_model=NetworkStats,
        )
        self.exclude_loopback: bool = exclude_loopback
        self.excluded_interfaces: Set[str] = set(excluded_interfaces or [])

        # Temporal baseline tracking per interface:
        # {nic_name: {"bytes_sent": int, "bytes_recv": int, "timestamp": float}}
        self._interfaces_state: Dict[str, Dict[str, Any]] = {}
        init_time: float = time.monotonic()
        self._global_last_time: float = init_time
        self._global_last_bytes_sent: int = 0
        self._global_last_bytes_recv: int = 0

        # Capture initial baseline during initialization
        self._initialize_baselines(init_time)

    def _initialize_baselines(self, now: float) -> None:
        """Initialize starting byte counters to prepare for delta throughput calculation."""
        self._global_last_time = now

        try:
            # Query per-interface counters
            raw_io = psutil.net_io_counters(pernic=True)
            if isinstance(raw_io, dict):
                for nic, io in raw_io.items():
                    if self._should_exclude(nic):
                        continue
                    self._interfaces_state[nic] = {
                        "bytes_sent": int(max(0, io.bytes_sent)),
                        "bytes_recv": int(max(0, io.bytes_recv)),
                        "timestamp": now,
                    }
                self._global_last_bytes_sent = sum(
                    s["bytes_sent"] for s in self._interfaces_state.values()
                )
                self._global_last_bytes_recv = sum(
                    s["bytes_recv"] for s in self._interfaces_state.values()
                )
            elif raw_io is not None:
                # Handle mock/fallback object where net_io_counters returns a single object
                self._global_last_bytes_sent = int(max(0, raw_io.bytes_sent))
                self._global_last_bytes_recv = int(max(0, raw_io.bytes_recv))
                self._interfaces_state["default"] = {
                    "bytes_sent": self._global_last_bytes_sent,
                    "bytes_recv": self._global_last_bytes_recv,
                    "timestamp": now,
                }
        except (AttributeError, NotImplementedError, OSError, RuntimeError) as exc:
            self.logger.debug("Baseline network initialization error: %s", exc)

    def _should_exclude(self, nic_name: str) -> bool:
        """Determine whether an interface should be skipped (e.g. loopback)."""
        if nic_name in self.excluded_interfaces:
            return True

        if self.exclude_loopback:
            clean_name = nic_name.strip().lower()
            # Standard Linux 'lo', 'lo0', or Windows 'Loopback Pseudo-Interface 1'
            if clean_name == "lo" or clean_name.startswith("lo") or "loopback" in clean_name:
                return True

        return False

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Collect network metrics across all active physical and virtual interfaces.

        Args:
            resource: Optional target resource specification (defaults to local host).

        Returns:
            Optional[Dict[str, Any]]: Metrics conforming to the NetworkStats schema.
        """
        now = time.monotonic()

        try:
            raw_io = psutil.net_io_counters(pernic=True)
        except Exception as exc:
            self.logger.warning("Failed to query psutil.net_io_counters: %s", exc)
            return None

        if not raw_io:
            return None

        # Fetch NIC hardware states (link up, link speed) where supported
        if_stats: Dict[str, Any] = {}
        try:
            if_stats = psutil.net_if_stats()
        except Exception:
            pass

        collected_interfaces: List[Dict[str, Any]] = []

        total_bytes_sent = 0
        total_bytes_recv = 0
        total_packets_sent = 0
        total_packets_recv = 0
        total_err_in = 0
        total_err_out = 0
        total_drop_in = 0
        total_drop_out = 0
        accumulated_tx_throughput: Optional[float] = None
        accumulated_rx_throughput: Optional[float] = None

        # Case 1: Standard dictionary of per-interface metrics
        if isinstance(raw_io, dict):
            current_active_nics = set()

            for nic, io in raw_io.items():
                if self._should_exclude(nic):
                    continue

                current_active_nics.add(nic)

                cur_sent = int(max(0, io.bytes_sent))
                cur_recv = int(max(0, io.bytes_recv))
                pkt_sent = int(max(0, io.packets_sent))
                pkt_recv = int(max(0, io.packets_recv))
                err_in = int(max(0, getattr(io, "errin", 0)))
                err_out = int(max(0, getattr(io, "errout", 0)))
                drop_in = int(max(0, getattr(io, "dropin", 0)))
                drop_out = int(max(0, getattr(io, "dropout", 0)))

                # Accumulate system-wide totals
                total_bytes_sent += cur_sent
                total_bytes_recv += cur_recv
                total_packets_sent += pkt_sent
                total_packets_recv += pkt_recv
                total_err_in += err_in
                total_err_out += err_out
                total_drop_in += drop_in
                total_drop_out += drop_out

                tx_bps: Optional[float] = None
                rx_bps: Optional[float] = None
                total_bps: Optional[float] = None

                # Calculate interface throughput if prior observation exists
                if nic in self._interfaces_state:
                    prev = self._interfaces_state[nic]
                    elapsed = now - prev["timestamp"]

                    # Minimum time threshold to prevent division by zero / sub-millisecond anomalies
                    if elapsed >= 0.2:
                        delta_sent = cur_sent - prev["bytes_sent"]
                        delta_recv = cur_recv - prev["bytes_recv"]

                        # Handle counter wraps or network interface resets gracefully
                        if delta_sent < 0:
                            self.logger.warning(
                                "Counter discontinuity detected on interface %s (bytes_sent dropped from %d to %d). Resetting baseline.",
                                nic,
                                prev["bytes_sent"],
                                cur_sent,
                            )
                            tx_bps = 0.0
                        else:
                            tx_bps = float(delta_sent / elapsed)

                        if delta_recv < 0:
                            self.logger.warning(
                                "Counter discontinuity detected on interface %s (bytes_recv dropped from %d to %d). Resetting baseline.",
                                nic,
                                prev["bytes_recv"],
                                cur_recv,
                            )
                            rx_bps = 0.0
                        else:
                            rx_bps = float(delta_recv / elapsed)

                        total_bps = tx_bps + rx_bps

                        if accumulated_tx_throughput is None:
                            accumulated_tx_throughput = tx_bps
                            accumulated_rx_throughput = rx_bps
                        else:
                            accumulated_tx_throughput += tx_bps
                            accumulated_rx_throughput += rx_bps

                        # Update state for this interface after valid calculation window
                        self._interfaces_state[nic] = {
                            "bytes_sent": cur_sent,
                            "bytes_recv": cur_recv,
                            "timestamp": now,
                        }
                else:
                    self.logger.debug("Newly discovered network interface: %s", nic)
                    # Initialize baseline for new interface; throughput remains None on first reading
                    self._interfaces_state[nic] = {
                        "bytes_sent": cur_sent,
                        "bytes_recv": cur_recv,
                        "timestamp": now,
                    }

                # Link information
                nic_stat = if_stats.get(nic)
                is_up = nic_stat.isup if nic_stat else None
                speed_mbps = (
                    nic_stat.speed if nic_stat and nic_stat.speed and nic_stat.speed > 0 else None
                )

                collected_interfaces.append(
                    {
                        "interface_name": nic,
                        "bytes_sent": cur_sent,
                        "bytes_recv": cur_recv,
                        "packets_sent": pkt_sent,
                        "packets_recv": pkt_recv,
                        "err_in": err_in,
                        "err_out": err_out,
                        "drop_in": drop_in,
                        "drop_out": drop_out,
                        "tx_throughput_bps": tx_bps,
                        "rx_throughput_bps": rx_bps,
                        "total_throughput_bps": total_bps,
                        "is_up": is_up,
                        "speed_mbps": speed_mbps,
                    }
                )

            # Clean up disappearing interfaces (e.g. disconnected VPN or dynamic virtual adapters)
            disappeared = set(self._interfaces_state.keys()) - current_active_nics
            for dead_nic in disappeared:
                self.logger.debug("Removing disconnected interface from state: %s", dead_nic)
                self._interfaces_state.pop(dead_nic, None)

        else:
            # Case 2: Fallback when psutil net_io_counters returns a single object (e.g. in mocked unit tests)
            total_bytes_sent = int(max(0, raw_io.bytes_sent))
            total_bytes_recv = int(max(0, raw_io.bytes_recv))
            total_packets_sent = int(max(0, getattr(raw_io, "packets_sent", 0)))
            total_packets_recv = int(max(0, getattr(raw_io, "packets_recv", 0)))
            total_err_in = int(max(0, getattr(raw_io, "errin", 0)))
            total_err_out = int(max(0, getattr(raw_io, "errout", 0)))
            total_drop_in = int(max(0, getattr(raw_io, "dropin", 0)))
            total_drop_out = int(max(0, getattr(raw_io, "dropout", 0)))

            elapsed = now - self._global_last_time
            if elapsed >= 0.2:
                delta_sent = total_bytes_sent - self._global_last_bytes_sent
                delta_recv = total_bytes_recv - self._global_last_bytes_recv

                tx_bps = float(delta_sent / elapsed) if delta_sent >= 0 else 0.0
                rx_bps = float(delta_recv / elapsed) if delta_recv >= 0 else 0.0
                accumulated_tx_throughput = tx_bps
                accumulated_rx_throughput = rx_bps

            collected_interfaces.append(
                {
                    "interface_name": "default",
                    "bytes_sent": total_bytes_sent,
                    "bytes_recv": total_bytes_recv,
                    "packets_sent": total_packets_sent,
                    "packets_recv": total_packets_recv,
                    "err_in": total_err_in,
                    "err_out": total_err_out,
                    "drop_in": total_drop_in,
                    "drop_out": total_drop_out,
                    "tx_throughput_bps": accumulated_tx_throughput,
                    "rx_throughput_bps": accumulated_rx_throughput,
                    "total_throughput_bps": (
                        (accumulated_tx_throughput + accumulated_rx_throughput)
                        if (accumulated_tx_throughput is not None and accumulated_rx_throughput is not None)
                        else None
                    ),
                    "is_up": True,
                    "speed_mbps": None,
                }
            )

        # Update global temporal tracking
        self._global_last_time = now
        self._global_last_bytes_sent = total_bytes_sent
        self._global_last_bytes_recv = total_bytes_recv

        # Combined total throughput
        final_tx = accumulated_tx_throughput if accumulated_tx_throughput is not None else 0.0
        final_rx = accumulated_rx_throughput if accumulated_rx_throughput is not None else 0.0
        combined_total = final_tx + final_rx

        return {
            "bytes_sent": total_bytes_sent,
            "bytes_recv": total_bytes_recv,
            "tx_throughput_bps": final_tx,
            "rx_throughput_bps": final_rx,
            "total_throughput_bps": combined_total,
            "packets_sent": total_packets_sent,
            "packets_recv": total_packets_recv,
            "err_in": total_err_in,
            "err_out": total_err_out,
            "drop_in": total_drop_in,
            "drop_out": total_drop_out,
            "interfaces": collected_interfaces,
        }
