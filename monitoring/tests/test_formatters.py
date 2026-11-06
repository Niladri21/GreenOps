"""Unit tests for GreenOps telemetry data models and validation boundaries.

Tests serialization fidelity, physical range limits, and schema rejection
of invalid metric values.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


class TestTelemetryValidation:
    """Tests for validating Pydantic telemetry models and range invariants."""

    @pytest.fixture
    def valid_cpu(self) -> CPUStats:
        return CPUStats(
            usage_percent=45.2,
            per_cpu_percent=[40.0, 50.4],
            logical_cores=4,
            physical_cores=2,
            frequency_mhz=2500.0,
            context_switches=10000,
            interrupts=5000,
        )

    @pytest.fixture
    def valid_memory(self) -> MemoryStats:
        return MemoryStats(
            total_bytes=16_000_000_000,
            available_bytes=8_000_000_000,
            used_bytes=8_000_000_000,
            usage_percent=50.0,
            swap_total_bytes=2_000_000_000,
            swap_used_bytes=500_000_000,
            swap_percent=25.0,
        )

    @pytest.fixture
    def valid_disk(self) -> DiskStats:
        return DiskStats(
            total_bytes=500_000_000_000,
            used_bytes=200_000_000_000,
            free_bytes=300_000_000_000,
            usage_percent=40.0,
            read_bytes=1000,
            write_bytes=2000,
            read_count=10,
            write_count=20,
            mount_point="/",
        )

    @pytest.fixture
    def valid_network(self) -> NetworkStats:
        return NetworkStats(
            bytes_sent=500_000,
            bytes_recv=1_000_000,
            tx_throughput_bps=500.0,
            rx_throughput_bps=1000.0,
            packets_sent=50,
            packets_recv=100,
            err_in=0,
            err_out=0,
            drop_in=0,
            drop_out=0,
        )

    def test_valid_system_telemetry_payload(
        self,
        valid_cpu: CPUStats,
        valid_memory: MemoryStats,
        valid_disk: DiskStats,
        valid_network: NetworkStats,
    ) -> None:
        """Verify successful instantiation and serialization of master payload."""
        now = datetime.now(timezone.utc)
        payload = SystemTelemetryPayload(
            server_id="test-server-01",
            timestamp_utc=now,
            cpu=valid_cpu,
            memory=valid_memory,
            disk=valid_disk,
            network=valid_network,
        )

        assert payload.server_id == "test-server-01"
        assert payload.timestamp_utc == now

        # Test flat dict serialization for Pandas
        flat = payload.to_flat_dict()
        assert flat["server_id"] == "test-server-01"
        assert flat["cpu_usage_percent"] == 45.2
        assert flat["memory_total_bytes"] == 16_000_000_000
        assert flat["disk_usage_percent"] == 40.0
        assert flat["network_tx_throughput_bps"] == 500.0

        # Test JSON serialization
        json_str = payload.to_json()
        assert "test-server-01" in json_str

    def test_cpu_usage_percent_above_maximum_rejected(self) -> None:
        """Verify CPU utilization > 100% raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CPUStats(usage_percent=150.0)
        assert "usage_percent" in str(exc_info.value)

    def test_cpu_usage_percent_negative_rejected(self) -> None:
        """Verify negative CPU utilization raises ValidationError."""
        with pytest.raises(ValidationError):
            CPUStats(usage_percent=-5.0)

    def test_memory_negative_bytes_rejected(self) -> None:
        """Verify negative byte quantities are strictly rejected."""
        with pytest.raises(ValidationError):
            MemoryStats(
                total_bytes=-1000,
                available_bytes=500,
                used_bytes=500,
                usage_percent=50.0,
            )

    def test_disk_usage_percent_boundary_rejected(self) -> None:
        """Verify disk percentage > 100% is rejected."""
        with pytest.raises(ValidationError):
            DiskStats(
                total_bytes=1000,
                used_bytes=1000,
                free_bytes=0,
                usage_percent=101.0,
            )

    def test_network_negative_bytes_sent_rejected(self) -> None:
        """Verify negative network counters are rejected."""
        with pytest.raises(ValidationError):
            NetworkStats(bytes_sent=-1, bytes_recv=100)

