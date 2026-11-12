"""Unit tests for GreenOps hardware metric collectors.

Mocks psutil calls to verify deterministic extraction and graceful degradation
under sensor absence or OS permission restrictions.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import psutil
import pytest

from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.memory_collector import MemoryCollector
from monitoring.collectors.network_collector import NetworkCollector


class TestCPUCollector:
    """Test suite for CPU metrics extraction."""

    @patch("psutil.cpu_percent")
    @patch("psutil.cpu_count")
    @patch("psutil.cpu_freq")
    @patch("psutil.cpu_stats")
    def test_cpu_collector_success(
        self,
        mock_stats: MagicMock,
        mock_freq: MagicMock,
        mock_count: MagicMock,
        mock_percent: MagicMock,
    ) -> None:
        """Verify normal CPU metric collection with mock sensors."""
        mock_percent.side_effect = [
            0.0,
            [0.0, 0.0],  # Init warm-up calls
            45.5,  # Overall usage
            [40.0, 51.0],  # Per-core usage
        ]
        mock_count.side_effect = lambda logical: 8 if logical else 4

        mock_freq_obj = MagicMock()
        mock_freq_obj.current = 2400.0
        mock_freq.return_value = mock_freq_obj

        mock_stats_obj = MagicMock()
        mock_stats_obj.ctx_switches = 1000000
        mock_stats_obj.interrupts = 500000
        mock_stats.return_value = mock_stats_obj

        collector = CPUCollector()
        data = collector.collect()

        assert data is not None
        assert data["usage_percent"] == 45.5
        assert data["per_cpu_percent"] == [40.0, 51.0]
        assert data["logical_cores"] == 8
        assert data["physical_cores"] == 4
        assert data["frequency_mhz"] == 2400.0
        assert data["context_switches"] == 1000000
        assert data["interrupts"] == 500000

    @patch("psutil.cpu_percent")
    def test_cpu_collector_permission_denied_graceful(
        self, mock_percent: MagicMock
    ) -> None:
        """Verify collector returns None safely when psutil raises AccessDenied."""
        mock_percent.side_effect = psutil.AccessDenied()

        collector = CPUCollector()
        data = collector.collect()

        assert data is None

    @patch("psutil.cpu_percent")
    def test_cpu_collector_first_sample_calibration_and_nonblocking(
        self, mock_percent: MagicMock
    ) -> None:
        """Verify initial immediate collection calibrates with 0.1s window and subsequent collections are non-blocking."""
        mock_percent.side_effect = [
            0.0,
            [0.0],  # Init warm-up
            22.5,  # First collect overall
            [22.5],  # First collect per-core
            15.0,  # Second collect overall
            [15.0],  # Second collect per-core
        ]

        collector = CPUCollector()
        # First immediate collect uses interval=0.1 to avoid uninitialized zero
        data1 = collector.collect()
        assert data1 is not None
        assert data1["usage_percent"] == 22.5

        # Inspect calls for first collect: call args should have interval=0.1
        # Calls 0, 1: init (interval=None)
        # Calls 2, 3: first collect (interval=0.1)
        assert mock_percent.call_args_list[2].kwargs.get("interval") == 0.1
        assert mock_percent.call_args_list[3].kwargs.get("interval") == 0.1

        # Second collect uses non-blocking interval=None
        data2 = collector.collect()
        assert data2 is not None
        assert data2["usage_percent"] == 15.0
        assert mock_percent.call_args_list[4].kwargs.get("interval") is None
        assert mock_percent.call_args_list[5].kwargs.get("interval") is None


class TestMemoryCollector:
    """Test suite for memory metrics extraction."""

    @patch("psutil.virtual_memory")
    @patch("psutil.swap_memory")
    def test_memory_collector_success(
        self, mock_swap: MagicMock, mock_vmem: MagicMock
    ) -> None:
        """Verify virtual and swap memory metrics collection."""
        mock_vmem_obj = MagicMock()
        mock_vmem_obj.total = 16_000_000_000
        mock_vmem_obj.available = 8_000_000_000
        mock_vmem_obj.used = 8_000_000_000
        mock_vmem_obj.percent = 50.0
        mock_vmem.return_value = mock_vmem_obj

        mock_swap_obj = MagicMock()
        mock_swap_obj.total = 4_000_000_000
        mock_swap_obj.used = 1_000_000_000
        mock_swap_obj.percent = 25.0
        mock_swap.return_value = mock_swap_obj

        collector = MemoryCollector()
        data = collector.collect()

        assert data is not None
        assert data["total_bytes"] == 16_000_000_000
        assert data["available_bytes"] == 8_000_000_000
        assert data["used_bytes"] == 8_000_000_000
        assert data["usage_percent"] == 50.0
        assert data["swap_total_bytes"] == 4_000_000_000
        assert data["swap_used_bytes"] == 1_000_000_000
        assert data["swap_percent"] == 25.0

    @patch("psutil.virtual_memory")
    def test_memory_collector_error_handling(
        self, mock_vmem: MagicMock
    ) -> None:
        """Verify collector does not crash when virtual_memory raises OSError."""
        mock_vmem.side_effect = OSError("Virtual memory interface unavailable")

        collector = MemoryCollector()
        data = collector.collect()

        assert data is None


class TestDiskCollector:
    """Test suite for disk metrics extraction."""

    @patch("psutil.disk_usage")
    @patch("psutil.disk_io_counters")
    def test_disk_collector_success(
        self, mock_io: MagicMock, mock_usage: MagicMock
    ) -> None:
        """Verify filesystem capacity and I/O metrics collection."""
        mock_usage_obj = MagicMock()
        mock_usage_obj.total = 500_000_000_000
        mock_usage_obj.used = 250_000_000_000
        mock_usage_obj.free = 250_000_000_000
        mock_usage_obj.percent = 50.0
        mock_usage.return_value = mock_usage_obj

        mock_io_obj = MagicMock()
        mock_io_obj.read_bytes = 10_000_000
        mock_io_obj.write_bytes = 20_000_000
        mock_io_obj.read_count = 1000
        mock_io_obj.write_count = 2000
        mock_io.return_value = mock_io_obj

        collector = DiskCollector(mount_point="/")
        data = collector.collect()

        assert data is not None
        assert data["total_bytes"] == 500_000_000_000
        assert data["used_bytes"] == 250_000_000_000
        assert data["free_bytes"] == 250_000_000_000
        assert data["usage_percent"] == 50.0
        assert data["read_bytes"] == 10_000_000
        assert data["write_bytes"] == 20_000_000
        assert data["read_count"] == 1000
        assert data["write_count"] == 2000


class TestNetworkCollector:
    """Test suite for stateful network throughput collector."""

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_network_collector_throughput_delta(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Verify delta throughput computation across successive collection cycles."""
        mock_time.side_effect = [100.0, 101.0]

        io_init = MagicMock()
        io_init.bytes_sent = 1_000_000
        io_init.bytes_recv = 2_000_000
        io_init.packets_sent = 100
        io_init.packets_recv = 200
        io_init.errin = 0
        io_init.errout = 0
        io_init.dropin = 0
        io_init.dropout = 0

        io_cycle = MagicMock()
        io_cycle.bytes_sent = 1_005_000  # +5,000 bytes in 1 sec = 5,000 bps
        io_cycle.bytes_recv = 2_010_000  # +10,000 bytes in 1 sec = 10,000 bps
        io_cycle.packets_sent = 110
        io_cycle.packets_recv = 220
        io_cycle.errin = 0
        io_cycle.errout = 0
        io_cycle.dropin = 0
        io_cycle.dropout = 0

        mock_net_io.side_effect = [io_init, io_cycle]

        collector = NetworkCollector()
        data = collector.collect()

        assert data is not None
        assert data["bytes_sent"] == 1_005_000
        assert data["bytes_recv"] == 2_010_000
        assert pytest.approx(data["tx_throughput_bps"], rel=1e-2) == 5000.0
        assert pytest.approx(data["rx_throughput_bps"], rel=1e-2) == 10000.0

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_network_collector_interface_reset_negative_delta(
        self, mock_time: MagicMock, mock_net_io: MagicMock
    ) -> None:
        """Verify negative deltas (counter wrap or reset) default throughput safely to 0.0."""
        mock_time.side_effect = [100.0, 102.0]

        io_init = MagicMock(bytes_sent=5_000_000, bytes_recv=5_000_000)
        io_reset = MagicMock(
            bytes_sent=100,
            bytes_recv=200,
            packets_sent=1,
            packets_recv=2,
            errin=0,
            errout=0,
            dropin=0,
            dropout=0,
        )

        mock_net_io.side_effect = [io_init, io_reset]

        collector = NetworkCollector()
        data = collector.collect()

        assert data is not None
        assert data["tx_throughput_bps"] == 0.0
        assert data["rx_throughput_bps"] == 0.0

