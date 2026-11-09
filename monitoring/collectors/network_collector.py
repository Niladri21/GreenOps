"""GreenOps Monitoring Network Metrics Collector.

Stateful collector that calculates real-time transmission and reception throughput
in bytes per second (bps) from temporal byte deltas, while capturing cumulative
packet counters, transmission errors, and packet drops.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
except ImportError:
    from collectors.base import BaseCollector, safe_collector


class NetworkCollector(BaseCollector):
    """Stateful collector for network traffic throughput and interface metrics."""

    def __init__(self) -> None:
        super().__init__(name="NetworkCollector")
        self._last_time: float = time.monotonic()
        self._last_bytes_sent: int = 0
        self._last_bytes_recv: int = 0

        try:
            initial_io = psutil.net_io_counters()
            if initial_io:
                self._last_bytes_sent = int(max(0, initial_io.bytes_sent))
                self._last_bytes_recv = int(max(0, initial_io.bytes_recv))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

    @safe_collector()
    def collect(self) -> Optional[Dict[str, Any]]:
        now = time.monotonic()
        net_io = psutil.net_io_counters()

        if not net_io:
            return None

        current_bytes_sent = int(max(0, net_io.bytes_sent))
        current_bytes_recv = int(max(0, net_io.bytes_recv))
        packets_sent = int(max(0, net_io.packets_sent))
        packets_recv = int(max(0, net_io.packets_recv))
        err_in = int(max(0, net_io.errin))
        err_out = int(max(0, net_io.errout))
        drop_in = int(max(0, net_io.dropin))
        drop_out = int(max(0, net_io.dropout))

        time_delta = now - self._last_time
        tx_throughput_bps = 0.0
        rx_throughput_bps = 0.0

        # Protect against artificial spike on sub-second initial collection (< 0.2s)
        if time_delta >= 0.2:
            delta_sent = current_bytes_sent - self._last_bytes_sent
            delta_recv = current_bytes_recv - self._last_bytes_recv

            if delta_sent >= 0:
                tx_throughput_bps = float(delta_sent / time_delta)
            if delta_recv >= 0:
                rx_throughput_bps = float(delta_recv / time_delta)

        # Update persistent baseline state
        self._last_time = now
        self._last_bytes_sent = current_bytes_sent
        self._last_bytes_recv = current_bytes_recv

        return {
            "bytes_sent": current_bytes_sent,
            "bytes_recv": current_bytes_recv,
            "tx_throughput_bps": tx_throughput_bps,
            "rx_throughput_bps": rx_throughput_bps,
            "packets_sent": packets_sent,
            "packets_recv": packets_recv,
            "err_in": err_in,
            "err_out": err_out,
            "drop_in": drop_in,
            "drop_out": drop_out,
        }
