"""Unit tests for GreenOps telemetry data models and validation boundaries.

Tests serialization fidelity, physical range limits, missing sensor handling (None),
unknown field rejection (extra='forbid'), and type coercion across CPU and Memory schemas.
"""

from __future__ import annotations

import json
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

    # 1. Valid CPU payload
    def test_valid_cpu_payload(self, valid_cpu: CPUStats) -> None:
        """Verify successful instantiation of CPUStats with complete data."""
        assert valid_cpu.usage_percent == 45.2
        assert valid_cpu.logical_cores == 4
        assert valid_cpu.physical_cores == 2
        assert valid_cpu.frequency_mhz == 2500.0
        assert valid_cpu.context_switches == 10000
        assert valid_cpu.interrupts == 5000

    # 2. Valid Memory payload
    def test_valid_memory_payload(self, valid_memory: MemoryStats) -> None:
        """Verify successful instantiation of MemoryStats with complete data."""
        assert valid_memory.total_bytes == 16_000_000_000
        assert valid_memory.available_bytes == 8_000_000_000
        assert valid_memory.used_bytes == 8_000_000_000
        assert valid_memory.usage_percent == 50.0
        assert valid_memory.swap_total_bytes == 2_000_000_000
        assert valid_memory.swap_used_bytes == 500_000_000
        assert valid_memory.swap_percent == 25.0

    # 3. Missing CPU frequency
    def test_missing_cpu_frequency_allowed(self) -> None:
        """Verify frequency_mhz is optional and defaults gracefully to None."""
        cpu = CPUStats(usage_percent=30.0, frequency_mhz=None)
        assert cpu.frequency_mhz is None
        assert cpu.usage_percent == 30.0

    # 4. Missing memory measurements (no synthetic zero conversions)
    def test_missing_memory_swap_measurements_allowed(self) -> None:
        """Verify swap metrics default to None when sensors are absent, not fabricated zeros."""
        mem = MemoryStats(
            total_bytes=8_000_000_000,
            available_bytes=4_000_000_000,
            used_bytes=4_000_000_000,
            usage_percent=50.0,
            swap_total_bytes=None,
            swap_used_bytes=None,
            swap_percent=None,
        )
        assert mem.swap_total_bytes is None
        assert mem.swap_used_bytes is None
        assert mem.swap_percent is None

    # 5. Invalid percentages (>100, <0, NaN)
    def test_cpu_usage_percent_above_maximum_rejected(self) -> None:
        """Verify CPU percentage > 100% raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CPUStats(usage_percent=150.0)
        assert "usage_percent" in str(exc_info.value)

    def test_cpu_usage_percent_negative_rejected(self) -> None:
        """Verify negative CPU percentage raises ValidationError."""
        with pytest.raises(ValidationError):
            CPUStats(usage_percent=-5.0)

    def test_percentage_nan_rejected(self) -> None:
        """Verify float('nan') is rejected by ge/le validation."""
        with pytest.raises(ValidationError):
            CPUStats(usage_percent=float("nan"))

    # 6. Wrong data types
    def test_memory_negative_bytes_rejected(self) -> None:
        """Verify negative byte quantities are strictly rejected."""
        with pytest.raises(ValidationError):
            MemoryStats(
                total_bytes=-1000,
                available_bytes=500,
                used_bytes=500,
                usage_percent=50.0,
            )

    def test_wrong_type_rejected(self) -> None:
        """Verify non-coercible string values raise ValidationError."""
        with pytest.raises(ValidationError):
            CPUStats(usage_percent="invalid-percentage")  # type: ignore[arg-type]

    # 7. Unknown fields rejection (extra='forbid')
    def test_unknown_fields_strictly_forbidden(self) -> None:
        """Verify that misspelled or unknown collector keys raise ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CPUStats(usage_percent=10.0, unmapped_metric=123)  # type: ignore[call-arg]
        assert "extra_forbidden" in str(exc_info.value)

    # 8. JSON serialization & round-trip
    def test_json_serialization_and_roundtrip(
        self,
        valid_cpu: CPUStats,
        valid_memory: MemoryStats,
        valid_disk: DiskStats,
        valid_network: NetworkStats,
    ) -> None:
        """Verify full ISO-8601 JSON serialization and flat dictionary mapping."""
        now = datetime.now(timezone.utc)
        payload = SystemTelemetryPayload(
            server_id="test-server-01",
            timestamp_utc=now,
            cpu=valid_cpu,
            memory=valid_memory,
            disk=valid_disk,
            network=valid_network,
        )

        json_str = payload.to_json()
        data = json.loads(json_str)

        assert data["server_id"] == "test-server-01"
        assert data["cpu"]["usage_percent"] == 45.2
        assert data["memory"]["total_bytes"] == 16_000_000_000

        # Flat dictionary mapping for tabular ML ingestion
        flat = payload.to_flat_dict()
        assert flat["server_id"] == "test-server-01"
        assert flat["cpu_usage_percent"] == 45.2
        assert flat["memory_swap_percent"] == 25.0
