"""Comprehensive unit tests for GreenOps local infrastructure monitoring.

Validates multi-partition disk discovery, per-interface network throughput,
cached hardware inventory, provenance tagging, and scheduler orchestration.
"""

from __future__ import annotations

import collections
import time
from datetime import datetime, timezone
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest

from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.hardware_collector import HardwareCollector
from monitoring.collectors.network_collector import NetworkCollector
from monitoring.config.settings import Settings
from monitoring.engine.scheduler import CollectionEngine
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskPartitionStats,
    DiskStats,
    HardwareStats,
    MemoryStats,
    NetworkInterfaceStats,
    NetworkStats,
    SystemTelemetryPayload,
)

PartitionNamedTuple = collections.namedtuple(
    "sdiskpart", ["device", "mountpoint", "fstype", "opts"]
)
NetIoNamedTuple = collections.namedtuple(
    "snetio",
    [
        "bytes_sent",
        "bytes_recv",
        "packets_sent",
        "packets_recv",
        "errin",
        "errout",
        "dropin",
        "dropout",
    ],
)
NetIfStatNamedTuple = collections.namedtuple("snicstats", ["isup", "duplex", "speed", "mtu", "flags"])


class TestLocalDiskCollector:
    """Test suite for multi-partition disk monitoring."""

    @patch("psutil.disk_partitions")
    @patch("psutil.disk_usage")
    @patch("psutil.disk_io_counters")
    def test_disk_collector_multiple_partitions(
        self,
        mock_io: MagicMock,
        mock_usage: MagicMock,
        mock_partitions: MagicMock,
    ) -> None:
        """Verify discovery and per-volume collection across multiple partitions."""
        mock_partitions.return_value = [
            PartitionNamedTuple(device="C:\\", mountpoint="C:\\", fstype="NTFS", opts="rw"),
            PartitionNamedTuple(device="D:\\", mountpoint="D:\\", fstype="NTFS", opts="rw"),
        ]

        def usage_for_mount(m_point: str) -> MagicMock:
            obj = MagicMock()
            if "C:" in m_point:
                obj.total = 100_000_000_000
                obj.used = 60_000_000_000
                obj.free = 40_000_000_000
                obj.percent = 60.0
            else:
                obj.total = 500_000_000_000
                obj.used = 100_000_000_000
                obj.free = 400_000_000_000
                obj.percent = 20.0
            return obj

        mock_usage.side_effect = usage_for_mount
        mock_io.return_value = MagicMock(read_bytes=1000, write_bytes=2000, read_count=10, write_count=20)

        collector = DiskCollector(mount_point="C:\\")
        data = collector.collect()

        assert data is not None
        assert data["mount_point"] == "C:\\"
        assert data["total_bytes"] == 100_000_000_000
        assert data["usage_percent"] == 60.0

        # Partitions breakdown
        assert len(data["partitions"]) == 2
        p_c = next(p for p in data["partitions"] if p["mount_point"] == "C:\\")
        p_d = next(p for p in data["partitions"] if p["mount_point"] == "D:\\")
        assert p_c["usage_percent"] == 60.0
        assert p_d["usage_percent"] == 20.0
        assert p_d["total_bytes"] == 500_000_000_000

    @patch("psutil.disk_partitions")
    @patch("psutil.disk_usage")
    @patch("psutil.disk_io_counters")
    def test_disk_collector_inaccessible_partition_skipped_gracefully(
        self,
        mock_io: MagicMock,
        mock_usage: MagicMock,
        mock_partitions: MagicMock,
    ) -> None:
        """Verify inaccessible drive letters (e.g. empty optical drive) do not crash collection."""
        mock_partitions.return_value = [
            PartitionNamedTuple(device="C:\\", mountpoint="C:\\", fstype="NTFS", opts="rw"),
            PartitionNamedTuple(device="E:\\", mountpoint="E:\\", fstype="CDFS", opts="ro"),
        ]

        def usage_side_effect(m_point: str) -> MagicMock:
            if "E:" in m_point:
                raise PermissionError("WinError 21: The device is not ready")
            return MagicMock(total=1000, used=500, free=500, percent=50.0)

        mock_usage.side_effect = usage_side_effect
        mock_io.return_value = None

        collector = DiskCollector(mount_point="C:\\")
        data = collector.collect()

        assert data is not None
        assert len(data["partitions"]) == 1
        assert data["partitions"][0]["mount_point"] == "C:\\"

    @patch("psutil.disk_partitions")
    @patch("psutil.disk_usage")
    def test_disk_collector_virtual_fstype_excluded(
        self,
        mock_usage: MagicMock,
        mock_partitions: MagicMock,
    ) -> None:
        """Verify squashfs and tmpfs mounts are filtered out by default."""
        mock_partitions.return_value = [
            PartitionNamedTuple(device="/dev/sda1", mountpoint="/", fstype="ext4", opts="rw"),
            PartitionNamedTuple(device="/dev/loop0", mountpoint="/snap/core", fstype="squashfs", opts="ro"),
            PartitionNamedTuple(device="tmpfs", mountpoint="/run", fstype="tmpfs", opts="rw"),
        ]
        mock_usage.return_value = MagicMock(total=1000, used=300, free=700, percent=30.0)

        collector = DiskCollector(mount_point="/")
        data = collector.collect()

        assert data is not None
        assert len(data["partitions"]) == 1
        assert data["partitions"][0]["mount_point"] == "/"


class TestLocalNetworkCollector:
    """Test suite for per-interface network throughput collection."""

    @patch("psutil.net_if_stats")
    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_network_collector_per_interface_metrics_and_throughput(
        self,
        mock_time: MagicMock,
        mock_net_io: MagicMock,
        mock_if_stats: MagicMock,
    ) -> None:
        """Verify per-NIC throughput calculation using monotonic delta."""
        # Baseline call in __init__, then first harvest cycle
        mock_time.side_effect = [100.0, 102.0]

        mock_if_stats.return_value = {
            "eth0": NetIfStatNamedTuple(isup=True, duplex=2, speed=1000, mtu=1500, flags="up"),
            "wlan0": NetIfStatNamedTuple(isup=True, duplex=2, speed=300, mtu=1500, flags="up"),
        }

        io_init = {
            "eth0": NetIoNamedTuple(1_000_000, 2_000_000, 100, 200, 0, 0, 0, 0),
            "wlan0": NetIoNamedTuple(500_000, 500_000, 50, 50, 0, 0, 0, 0),
        }
        # After 2.0s: eth0 sent +10,000 bytes (5,000 bps), recv +20,000 bytes (10,000 bps)
        io_cycle = {
            "eth0": NetIoNamedTuple(1_010_000, 2_020_000, 110, 220, 0, 0, 0, 0),
            "wlan0": NetIoNamedTuple(502_000, 504_000, 55, 55, 0, 0, 0, 0),
        }
        mock_net_io.side_effect = [io_init, io_cycle]

        collector = NetworkCollector(exclude_loopback=True)
        data = collector.collect()

        assert data is not None
        assert len(data["interfaces"]) == 2

        eth0 = next(i for i in data["interfaces"] if i["interface_name"] == "eth0")
        assert eth0["is_up"] is True
        assert eth0["speed_mbps"] == 1000
        assert pytest.approx(eth0["tx_throughput_bps"], rel=1e-2) == 5000.0
        assert pytest.approx(eth0["rx_throughput_bps"], rel=1e-2) == 10000.0
        assert pytest.approx(eth0["total_throughput_bps"], rel=1e-2) == 15000.0

    @patch("psutil.net_io_counters")
    @patch("time.monotonic")
    def test_network_collector_excludes_loopback(
        self,
        mock_time: MagicMock,
        mock_net_io: MagicMock,
    ) -> None:
        """Verify loopback adapters on Linux ('lo') and Windows ('Loopback') are filtered."""
        mock_time.side_effect = [10.0, 11.0]

        io_data = {
            "eth0": NetIoNamedTuple(1000, 1000, 10, 10, 0, 0, 0, 0),
            "lo": NetIoNamedTuple(5000, 5000, 50, 50, 0, 0, 0, 0),
            "Loopback Pseudo-Interface 1": NetIoNamedTuple(2000, 2000, 20, 20, 0, 0, 0, 0),
        }
        mock_net_io.side_effect = [io_data, io_data]

        collector = NetworkCollector(exclude_loopback=True)
        data = collector.collect()

        assert data is not None
        names = [i["interface_name"] for i in data["interfaces"]]
        assert "eth0" in names
        assert "lo" not in names
        assert "Loopback Pseudo-Interface 1" not in names


class TestHardwareCollector:
    """Test suite for static hardware inventory collection and caching."""

    @patch("platform.processor")
    @patch("psutil.virtual_memory")
    @patch("psutil.disk_partitions")
    def test_hardware_collector_metadata_and_inventory(
        self,
        mock_partitions: MagicMock,
        mock_vmem: MagicMock,
        mock_processor: MagicMock,
    ) -> None:
        """Verify hardware inventory extraction."""
        mock_processor.return_value = "Intel Core i7-11800H @ 2.30GHz"
        mock_vmem.return_value = MagicMock(total=34_359_738_368)
        mock_partitions.return_value = [
            PartitionNamedTuple(device="C:\\", mountpoint="C:\\", fstype="NTFS", opts="rw")
        ]

        collector = HardwareCollector(refresh_interval_seconds=3600)
        data = collector.collect()

        assert data is not None
        assert len(data["hostname"]) > 0
        assert data["processor"] == "Intel Core i7-11800H @ 2.30GHz"
        assert data["total_memory_bytes"] == 34_359_738_368
        assert len(data["disk_inventory"]) == 1
        assert data["disk_inventory"][0]["mount_point"] == "C:\\"

    @patch("time.monotonic")
    def test_hardware_collector_caching_behavior(
        self,
        mock_time: MagicMock,
    ) -> None:
        """Verify hardware metadata is cached and only re-queried after refresh_interval expires."""
        mock_time.side_effect = [100.0, 150.0, 4000.0]

        collector = HardwareCollector(refresh_interval_seconds=3600)
        with patch.object(collector, "_collect_hardware_metadata") as mock_gather:
            mock_gather.return_value = {"hostname": "node-1", "operating_system": "linux"}

            # Cycle 1: Cache miss (gather invoked)
            r1 = collector.collect()
            assert r1["hostname"] == "node-1"
            assert mock_gather.call_count == 1

            # Cycle 2: After 50s, cache hit (gather NOT invoked)
            r2 = collector.collect()
            assert r2["hostname"] == "node-1"
            assert mock_gather.call_count == 1

            # Cycle 3: After 3900s, cache expired (gather invoked again)
            r3 = collector.collect()
            assert mock_gather.call_count == 2


class TestLocalSchedulerAndProvenance:
    """Test suite for CollectionEngine orchestration with zero synthetic zero fabrication."""

    @patch("monitoring.config.settings.Settings.get_or_create_server_id")
    def test_scheduler_harvest_preserves_none_without_zero_fabrication(
        self,
        mock_get_server_id: MagicMock,
    ) -> None:
        """Verify scheduler sets models to None when collectors fail rather than fabricating 0.0."""
        mock_get_server_id.return_value = "test-host-uuid"
        engine = CollectionEngine()

        # Simulate CPU collector returning None (e.g. permission restriction)
        engine.cpu_collector.collect = MagicMock(return_value=None)
        # Simulate Memory collector returning valid data
        engine.memory_collector.collect = MagicMock(
            return_value={"total_bytes": 1000, "available_bytes": 500, "used_bytes": 500, "usage_percent": 50.0}
        )

        payload = engine._harvest_cycle()

        assert payload is not None
        assert payload.server_id == "test-host-uuid"
        # CPU is strictly None, NOT fabricated as CPUStats(usage_percent=0.0)
        assert payload.cpu is None
        assert payload.memory is not None
        assert payload.memory.total_bytes == 1000
        assert len(payload.sample_id) > 0
        assert payload.collection_interval_seconds == engine.polling_interval

