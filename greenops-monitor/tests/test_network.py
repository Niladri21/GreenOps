"""Tests for GreenOps Monitor Network Collector."""

from __future__ import annotations

import sys
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from collectors.network import NetworkCollector
from core.models import NetworkStats

IOCounters = namedtuple("IOCounters", ["bytes_sent", "bytes_recv", "packets_sent", "packets_recv"])


class TestNetworkCollector:
    """Test suite for network throughput and counter collection."""

    def test_collect_real_system_network(self) -> None:
        """Verify real network counters are harvested and structured properly."""
        collector = NetworkCollector()
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, NetworkStats)
        assert stats.bytes_sent >= 0
        assert stats.bytes_recv >= 0
        assert stats.packets_sent >= 0
        assert stats.packets_recv >= 0
        assert stats.tx_throughput_bps is not None and stats.tx_throughput_bps >= 0.0
        assert stats.rx_throughput_bps is not None and stats.rx_throughput_bps >= 0.0
        assert len(stats.interfaces) >= 1

    def test_throughput_delta_calculation(self) -> None:
        """Verify stateful throughput math over elapsed time."""
        collector = NetworkCollector(include_loopback=True)

        mock_counters_t0 = {
            "eth0": IOCounters(bytes_sent=1000, bytes_recv=2000, packets_sent=10, packets_recv=20),
        }
        mock_counters_t1 = {
            "eth0": IOCounters(bytes_sent=3000, bytes_recv=6000, packets_sent=30, packets_recv=50),
        }

        with patch("psutil.net_io_counters", return_value=mock_counters_t0):
            with patch("time.monotonic", return_value=100.0):
                s0 = collector.collect()
                assert s0 is not None
                # First tick baseline
                assert s0.tx_throughput_bps == 0.0
                assert s0.rx_throughput_bps == 0.0

        # Advance time by 2.0 seconds with +2000 bytes sent (+1000 B/s) and +4000 bytes recv (+2000 B/s)
        with patch("psutil.net_io_counters", return_value=mock_counters_t1):
            with patch("time.monotonic", return_value=102.0):
                s1 = collector.collect()
                assert s1 is not None
                assert s1.tx_throughput_bps == 1000.0
                assert s1.rx_throughput_bps == 2000.0
                assert s1.total_throughput_bps == 3000.0

    def test_counter_wrap_around_or_reboot_resilience(self) -> None:
        """Verify counter reset (current < prev) does not yield negative rates."""
        collector = NetworkCollector()

        mock_counters_t0 = {
            "eth0": IOCounters(bytes_sent=100000, bytes_recv=100000, packets_sent=100, packets_recv=100),
        }
        mock_counters_reboot = {
            "eth0": IOCounters(bytes_sent=500, bytes_recv=800, packets_sent=5, packets_recv=8),
        }

        with patch("psutil.net_io_counters", return_value=mock_counters_t0):
            with patch("time.monotonic", return_value=50.0):
                collector.collect()

        with patch("psutil.net_io_counters", return_value=mock_counters_reboot):
            with patch("time.monotonic", return_value=52.0):
                s_reboot = collector.collect()
                assert s_reboot is not None
                assert s_reboot.tx_throughput_bps == 0.0
                assert s_reboot.rx_throughput_bps == 0.0
                assert s_reboot.total_throughput_bps == 0.0

    def test_loopback_filtering(self) -> None:
        """Verify loopback devices are filtered unless explicitly included."""
        mock_counters = {
            "lo": IOCounters(bytes_sent=5000, bytes_recv=5000, packets_sent=50, packets_recv=50),
            "eth0": IOCounters(bytes_sent=1000, bytes_recv=1000, packets_sent=10, packets_recv=10),
        }

        # Exclude loopback
        col_no_loop = NetworkCollector(include_loopback=False)
        with patch("psutil.net_io_counters", return_value=mock_counters):
            s_filtered = col_no_loop.collect()
            assert s_filtered is not None
            nic_names = [nic.interface_name for nic in s_filtered.interfaces]
            assert "eth0" in nic_names
            assert "lo" not in nic_names
            assert s_filtered.bytes_sent == 1000

        # Include loopback
        col_with_loop = NetworkCollector(include_loopback=True)
        with patch("psutil.net_io_counters", return_value=mock_counters):
            s_all = col_with_loop.collect()
            assert s_all is not None
            nic_names = [nic.interface_name for nic in s_all.interfaces]
            assert "lo" in nic_names
            assert "eth0" in nic_names
            assert s_all.bytes_sent == 6000
