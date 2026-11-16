"""Comprehensive test suite for GreenOps Network Monitoring Collector.

Verifies:
1. Normal counter increments.
2. Upload throughput calculation.
3. Download throughput calculation.
4. Total throughput calculation.
5. First reading (null throughput).
6. Counter reset (negative difference rejection & baseline reset).
7. Network interface disappearance (state cleanup).
8. Multiple network interfaces handled concurrently.
9. Unexpectedly short elapsed time (zero or < 0.2s division-by-zero protection).
10. Live hardware local integration test.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure greenops-monitor root directory is in sys.path
_MONITOR_ROOT = Path(__file__).resolve().parent.parent
if str(_MONITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_MONITOR_ROOT))

import pytest

from collectors.network import NetworkCollector
from core.models import NetworkStats
from monitoring.collectors.network_collector import NetworkCollector as CanonicalNetworkCollector


class MockNetIOCounters:
    """Mock container mimicking psutil._common.snetio namedtuple."""

    def __init__(
        self,
        bytes_sent: int,
        bytes_recv: int,
        packets_sent: int = 100,
        packets_recv: int = 100,
        errin: int = 0,
        errout: int = 0,
        dropin: int = 0,
        dropout: int = 0,
    ) -> None:
        self.bytes_sent = bytes_sent
        self.bytes_recv = bytes_recv
        self.packets_sent = packets_sent
        self.packets_recv = packets_recv
        self.errin = errin
        self.errout = errout
        self.dropin = dropin
        self.dropout = dropout


class TestNetworkCollectorMocked:
    """Unit tests using mocked psutil counters for deterministic rate verification."""

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_first_reading_throughput_is_null_for_new_interface(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirement 5: First reading for a newly observed interface must have null throughput."""
        mock_time.return_value = 1000.0
        # Empty at init
        mock_net_io.return_value = {}
        collector = CanonicalNetworkCollector(exclude_loopback=True)

        # First appearance of 'eth0'
        mock_time.return_value = 1001.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=10_000, bytes_recv=20_000),
        }

        result = collector.collect()
        assert result is not None
        eth0 = next(i for i in result["interfaces"] if i["interface_name"] == "eth0")
        assert eth0["bytes_sent"] == 10_000
        assert eth0["bytes_recv"] == 20_000
        assert eth0["tx_throughput_bps"] is None
        assert eth0["rx_throughput_bps"] is None
        assert eth0["total_throughput_bps"] is None

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_normal_counter_increments_and_throughput_calculations(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirements 1, 2, 3, 4: Normal counter increments, upload rate, download rate, and total throughput."""
        # Baseline during __init__
        mock_time.return_value = 100.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=1_000_000, bytes_recv=2_000_000),
        }
        collector = CanonicalNetworkCollector(exclude_loopback=True)

        # After 2.0 seconds: sent +100,000 bytes, recv +200,000 bytes
        mock_time.return_value = 102.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=1_100_000, bytes_recv=2_200_000),
        }

        result = collector.collect()
        assert result is not None
        eth0 = next(i for i in result["interfaces"] if i["interface_name"] == "eth0")

        expected_tx = 100_000 / 2.0  # 50,000.0 bytes/sec
        expected_rx = 200_000 / 2.0  # 100,000.0 bytes/sec
        expected_total = expected_tx + expected_rx  # 150,000.0 bytes/sec

        assert pytest.approx(eth0["tx_throughput_bps"], rel=1e-3) == expected_tx
        assert pytest.approx(eth0["rx_throughput_bps"], rel=1e-3) == expected_rx
        assert pytest.approx(eth0["total_throughput_bps"], rel=1e-3) == expected_total

        # Global aggregate rates
        assert pytest.approx(result["tx_throughput_bps"], rel=1e-3) == expected_tx
        assert pytest.approx(result["rx_throughput_bps"], rel=1e-3) == expected_rx
        assert pytest.approx(result["total_throughput_bps"], rel=1e-3) == expected_total

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_counter_reset_rejects_negative_differences(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirement 6: Counter reset rejects negative differences and resets baseline safely."""
        mock_time.return_value = 100.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=5_000_000, bytes_recv=5_000_000),
        }
        collector = CanonicalNetworkCollector(exclude_loopback=True)

        # Device reboot / counter reset: counters drop to low values
        mock_time.return_value = 102.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=500, bytes_recv=600),
        }

        result = collector.collect()
        assert result is not None
        eth0 = next(i for i in result["interfaces"] if i["interface_name"] == "eth0")

        # Negative differences rejected: clamped to 0.0, baseline reset
        assert eth0["tx_throughput_bps"] == 0.0
        assert eth0["rx_throughput_bps"] == 0.0
        assert eth0["total_throughput_bps"] == 0.0

        # Subsequent reading builds upon the reset baseline
        mock_time.return_value = 104.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=2500, bytes_recv=4600),
        }
        res2 = collector.collect()
        assert res2 is not None
        eth0_cycle2 = next(i for i in res2["interfaces"] if i["interface_name"] == "eth0")
        assert pytest.approx(eth0_cycle2["tx_throughput_bps"], rel=1e-3) == (2500 - 500) / 2.0  # 1000.0
        assert pytest.approx(eth0_cycle2["rx_throughput_bps"], rel=1e-3) == (4600 - 600) / 2.0  # 2000.0

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_network_interface_disappearance(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirement 7: Evicts departed interfaces from internal temporal state."""
        mock_time.return_value = 100.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=1000, bytes_recv=2000),
            "tun0": MockNetIOCounters(bytes_sent=500, bytes_recv=500),  # VPN interface
        }
        collector = CanonicalNetworkCollector(exclude_loopback=True)
        assert "tun0" in collector._interfaces_state

        # VPN disconnects: tun0 disappears
        mock_time.return_value = 102.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=2000, bytes_recv=3000),
        }
        result = collector.collect()
        assert result is not None
        interface_names = [i["interface_name"] for i in result["interfaces"]]
        assert "eth0" in interface_names
        assert "tun0" not in interface_names
        assert "tun0" not in collector._interfaces_state

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_multiple_interfaces(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirement 8: Supports multiple network interfaces simultaneously."""
        mock_time.return_value = 100.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=10_000, bytes_recv=20_000),
            "wlan0": MockNetIOCounters(bytes_sent=5_000, bytes_recv=10_000),
        }
        collector = CanonicalNetworkCollector(exclude_loopback=True)

        mock_time.return_value = 101.0  # 1.0s elapsed
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=12_000, bytes_recv=24_000),  # +2k, +4k
            "wlan0": MockNetIOCounters(bytes_sent=6_000, bytes_recv=13_000),  # +1k, +3k
        }

        result = collector.collect()
        assert result is not None
        assert len(result["interfaces"]) == 2

        eth0 = next(i for i in result["interfaces"] if i["interface_name"] == "eth0")
        wlan0 = next(i for i in result["interfaces"] if i["interface_name"] == "wlan0")

        assert eth0["tx_throughput_bps"] == 2000.0
        assert eth0["rx_throughput_bps"] == 4000.0
        assert eth0["total_throughput_bps"] == 6000.0

        assert wlan0["tx_throughput_bps"] == 1000.0
        assert wlan0["rx_throughput_bps"] == 3000.0
        assert wlan0["total_throughput_bps"] == 4000.0

        # Total combined aggregate rates across all interfaces
        assert result["tx_throughput_bps"] == 3000.0
        assert result["rx_throughput_bps"] == 7000.0
        assert result["total_throughput_bps"] == 10000.0

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_unexpectedly_short_elapsed_time(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Requirement 9: Zero or sub-threshold elapsed time (< 0.2s) does not calculate throughput."""
        mock_time.return_value = 100.0
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=10_000, bytes_recv=20_000),
        }
        collector = CanonicalNetworkCollector(exclude_loopback=True)

        # Immediate follow-up call (0.05 seconds later)
        mock_time.return_value = 100.05
        mock_net_io.return_value = {
            "eth0": MockNetIOCounters(bytes_sent=10_100, bytes_recv=20_200),
        }

        result = collector.collect()
        assert result is not None
        eth0 = next(i for i in result["interfaces"] if i["interface_name"] == "eth0")
        # Throughput must remain None due to insufficient delta window
        assert eth0["tx_throughput_bps"] is None
        assert eth0["rx_throughput_bps"] is None

    @patch("psutil.net_io_counters")
    def test_filter_loopback_and_custom_excluded_interfaces(
        self, mock_net_io: MagicMock
    ) -> None:
        """Requirement 7 & 8: Exclude loopback interfaces and custom specified interfaces."""
        mock_net_io.return_value = {
            "lo": MockNetIOCounters(bytes_sent=999, bytes_recv=999),
            "Loopback Pseudo-Interface 1": MockNetIOCounters(bytes_sent=888, bytes_recv=888),
            "eth0": MockNetIOCounters(bytes_sent=1000, bytes_recv=2000),
            "docker0": MockNetIOCounters(bytes_sent=500, bytes_recv=500),
        }
        collector = CanonicalNetworkCollector(
            exclude_loopback=True, excluded_interfaces=["docker0"]
        )
        result = collector.collect()
        assert result is not None
        names = [i["interface_name"] for i in result["interfaces"]]
        assert "eth0" in names
        assert "lo" not in names
        assert "Loopback Pseudo-Interface 1" not in names
        assert "docker0" not in names


class TestGreenopsMonitorNetworkCollector:
    """Tests for the high-level greenops-monitor NetworkCollector wrapper."""

    def test_collect_dict_and_model_on_real_hardware(self) -> None:
        """Requirement 10: Local integration test using real hardware network statistics."""
        collector = NetworkCollector(include_loopback=False)
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, NetworkStats)
        assert stats.bytes_sent >= 0
        assert stats.bytes_recv >= 0

        # Sleep briefly to allow real network temporal delta
        time.sleep(0.25)

        dict_output = collector.collect_dict()
        assert dict_output is not None
        assert "bytes_sent" in dict_output
        assert "bytes_recv" in dict_output
        assert "upload_bytes_per_second" in dict_output
        assert "download_bytes_per_second" in dict_output
        assert "total_throughput_bytes_per_second" in dict_output
        assert "interfaces" in dict_output
        assert isinstance(dict_output["interfaces"], list)

        if dict_output["interfaces"]:
            iface = dict_output["interfaces"][0]
            assert "interface_name" in iface
            assert "bytes_sent" in iface
            assert "bytes_recv" in iface
            assert "upload_bytes_per_second" in iface
            assert "download_bytes_per_second" in iface
            assert "total_throughput_bytes_per_second" in iface
