"""Tests for GreenOps Monitor Telemetry Collectors."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from collectors.cpu import CPUCollector
from collectors.disk import DiskCollector
from collectors.memory import MemoryCollector
from collectors.system import SystemCollector
from core.models import CPUStats, DiskStats, MemoryStats, SystemStats


class TestCPUCollector:
    """Test suite for CPU metrics collection."""

    def test_collect_real_system_cpu(self) -> None:
        """Verify real hardware CPU metrics are properly captured and bounded."""
        collector = CPUCollector()
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, CPUStats)
        assert 0.0 <= stats.usage_percent <= 100.0
        if stats.physical_cores is not None:
            assert stats.physical_cores >= 1
        if stats.logical_cores is not None:
            assert stats.logical_cores >= 1
        if stats.frequency_mhz is not None:
            assert stats.frequency_mhz > 0.0

    def test_collect_cpu_psutil_failure_returns_none(self) -> None:
        """Verify collector returns None rather than raising an unhandled exception."""
        collector = CPUCollector()
        with patch("psutil.cpu_percent", side_effect=RuntimeError("Hardware sensor error")):
            result = collector.collect()
            assert result is None


class TestMemoryCollector:
    """Test suite for physical RAM telemetry collection."""

    def test_collect_real_system_memory(self) -> None:
        """Verify real physical memory metrics adhere to capacity rules."""
        collector = MemoryCollector()
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, MemoryStats)
        assert stats.total_bytes > 0
        assert stats.used_bytes >= 0
        assert stats.available_bytes >= 0
        assert 0.0 <= stats.usage_percent <= 100.0
        # Verification: used and available cannot exceed total capacity
        assert stats.used_bytes <= stats.total_bytes
        assert stats.available_bytes <= stats.total_bytes

    def test_collect_memory_failure_returns_none(self) -> None:
        """Verify failure returns None gracefully."""
        collector = MemoryCollector()
        with patch("psutil.virtual_memory", side_effect=OSError("Access denied")):
            assert collector.collect() is None


class TestDiskCollector:
    """Test suite for disk filesystem partition metrics."""

    def test_collect_real_system_disk(self) -> None:
        """Verify primary disk filesystem statistics."""
        collector = DiskCollector()
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, DiskStats)
        assert stats.total_bytes > 0
        assert stats.used_bytes >= 0
        assert stats.free_bytes >= 0
        assert 0.0 <= stats.usage_percent <= 100.0
        assert stats.mount_point != ""
        assert len(stats.partitions) >= 1

    def test_collect_disk_failure_returns_none(self) -> None:
        """Verify graceful handling when disk partitions cannot be queried."""
        collector = DiskCollector()
        with patch("psutil.disk_usage", side_effect=PermissionError("Permission denied")):
            assert collector.collect() is None


class TestSystemCollector:
    """Test suite for host system metadata and uptime telemetry."""

    def test_collect_real_system_metadata(self) -> None:
        """Verify host identification, OS platform, and boot uptime."""
        collector = SystemCollector()
        stats = collector.collect()

        assert stats is not None
        assert isinstance(stats, SystemStats)
        assert len(stats.server_id) >= 10
        assert len(stats.hostname) >= 1
        assert stats.operating_system in {"windows", "linux", "darwin"}
        if stats.uptime_seconds is not None:
            assert stats.uptime_seconds >= 0.0
        if stats.boot_time_utc is not None:
            assert stats.boot_time_utc.tzinfo is not None

    def test_explicit_server_id_preservation(self) -> None:
        """Verify explicit server UUID override is respected."""
        test_uuid = "12345678-1234-5678-1234-567812345678"
        collector = SystemCollector(explicit_server_id=test_uuid)
        assert collector.server_id == test_uuid
        stats = collector.collect()
        assert stats is not None
        assert stats.server_id == test_uuid

    def test_collect_dict_outputs_across_collectors(self) -> None:
        """Verify collect_dict outputs dictionaries matching prompt specifications."""
        cpu_d = CPUCollector().collect_dict()
        assert cpu_d is not None
        assert "utilization_percent" in cpu_d
        assert "physical_cores" in cpu_d
        assert "logical_cores" in cpu_d

        mem_d = MemoryCollector().collect_dict()
        assert mem_d is not None
        assert "total_bytes" in mem_d
        assert "used_bytes" in mem_d
        assert "available_bytes" in mem_d
        assert "utilization_percent" in mem_d

        disk_d = DiskCollector().collect_dict()
        assert disk_d is not None
        assert "total_bytes" in disk_d
        assert "used_bytes" in disk_d
        assert "free_bytes" in disk_d
        assert "utilization_percent" in disk_d
        assert "mount_point" in disk_d

        sys_d = SystemCollector().collect_dict()
        assert sys_d is not None
        assert "server_id" in sys_d
        assert "hostname" in sys_d
        assert "operating_system" in sys_d
        assert "os_version" in sys_d
        assert "uptime_seconds" in sys_d
        assert "timestamp_utc" in sys_d
