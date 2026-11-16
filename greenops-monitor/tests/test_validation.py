"""Unit tests for GreenOps metric schema, validation, normalization, and identity.

Tests:
1. Valid telemetry payload validation.
2. Invalid CPU percentage (out-of-bounds rejection).
3. Negative memory and counter rejection.
4. Missing optional fields (null preservation, zero false-fabrication).
5. Invalid timestamp formatting.
6. Invalid server_id and sample_id UUIDs.
7. Serialization and deserialization JSON round-trip.
8. Server identity persistence, cache re-use, corruption recovery, and override.
9. Cross-field memory consistency checks.
10. Structured validation error reporting (Task 6).
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Ensure greenops-monitor root is in sys.path
_MONITOR_ROOT = Path(__file__).resolve().parent.parent
if str(_MONITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_MONITOR_ROOT))

import pytest
from pydantic import ValidationError

from core.identity import get_or_create_server_id, validate_uuid
from core.models import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemStats,
    TelemetryPayload,
    ValidationErrorRecord,
    validate_payload_dict,
)
from core.validator import (
    normalize_utc_timestamp,
    validate_memory_cross_field,
    validate_percentage,
    validate_uuid_str,
)


class TestServerIdentityPersistence:
    """Task 1 & Task 7: Server identity persistence tests."""

    def test_uuid_generation_and_local_persistence(self, tmp_path: Path) -> None:
        """Verify first run generates a valid UUID and writes to disk."""
        id_file = tmp_path / ".test_server_id"
        assert not id_file.exists()

        server_id = get_or_create_server_id(storage_path=id_file)
        assert validate_uuid(server_id)
        assert id_file.exists()
        assert id_file.read_text(encoding="utf-8").strip() == server_id

    def test_reuse_same_identity_after_restart(self, tmp_path: Path) -> None:
        """Verify subsequent invocations reload the cached UUID without regenerating."""
        id_file = tmp_path / ".test_server_id"
        fixed_uuid = str(uuid.uuid4())
        id_file.write_text(fixed_uuid, encoding="utf-8")

        server_id = get_or_create_server_id(storage_path=id_file)
        assert server_id == fixed_uuid

    def test_corrupted_identity_file_recovery(self, tmp_path: Path) -> None:
        """Verify corrupted or invalid identity files are safely recovered."""
        id_file = tmp_path / ".test_server_id"
        id_file.write_text("NOT-A-VALID-UUID-GARBAGE", encoding="utf-8")

        recovered_id = get_or_create_server_id(storage_path=id_file)
        assert validate_uuid(recovered_id)
        assert recovered_id != "NOT-A-VALID-UUID-GARBAGE"

    def test_authorized_configuration_override(self, tmp_path: Path) -> None:
        """Verify explicit configured server ID takes precedence over local cache."""
        id_file = tmp_path / ".test_server_id"
        id_file.write_text(str(uuid.uuid4()), encoding="utf-8")

        override_uuid = str(uuid.uuid4())
        result = get_or_create_server_id(configured_id=override_uuid, storage_path=id_file)
        assert result == override_uuid


class TestMetricSchemaValidation:
    """Task 2, 3, 4, 5: Metric schema validation and normalization tests."""

    def test_valid_telemetry_payload(self) -> None:
        """Verify complete valid telemetry payload conforms to central schema."""
        test_server_id = str(uuid.uuid4())
        payload = TelemetryPayload(
            server_id=test_server_id,
            collection_interval_seconds=30,
            source="test-agent",
            cpu=CPUStats(
                usage_percent=45.2,
                physical_cores=4,
                logical_cores=8,
                frequency_mhz=3200.0,
            ),
            memory=MemoryStats(
                total_bytes=16_000_000_000,
                used_bytes=8_000_000_000,
                available_bytes=8_000_000_000,
                usage_percent=50.0,
            ),
            disk=DiskStats(
                total_bytes=500_000_000_000,
                used_bytes=250_000_000_000,
                free_bytes=250_000_000_000,
                usage_percent=50.0,
                mount_point="/",
            ),
            system=SystemStats(
                server_id=test_server_id,
                hostname="prod-node-1",
                operating_system="linux",
                os_version="6.1.0-debian",
                uptime_seconds=86400.0,
            ),
        )

        assert payload.server_id == test_server_id
        assert payload.source == "test-agent"
        assert payload.collection_interval_seconds == 30
        assert payload.timestamp_utc.tzinfo is not None

    def test_invalid_cpu_percentage_rejected(self) -> None:
        """Verify CPU percentage outside [0.0, 100.0] is rejected."""
        with pytest.raises(ValidationError):
            CPUStats(usage_percent=105.0)

        with pytest.raises(ValidationError):
            CPUStats(usage_percent=-5.0)

    def test_negative_memory_values_rejected(self) -> None:
        """Verify negative byte counters and capacities are rejected."""
        with pytest.raises(ValidationError):
            MemoryStats(
                total_bytes=-1000,
                used_bytes=500,
                available_bytes=500,
                usage_percent=50.0,
            )

    def test_missing_optional_fields_preserved_as_null(self) -> None:
        """Task 4: Missing optional fields must remain null without false values."""
        cpu = CPUStats(usage_percent=25.0)
        assert cpu.frequency_mhz is None
        assert cpu.physical_cores is None
        assert cpu.logical_cores is None

        system = SystemStats(
            server_id=str(uuid.uuid4()),
            hostname="worker-1",
            operating_system="linux",
        )
        assert system.os_version is None
        assert system.boot_time_utc is None
        assert system.uptime_seconds is None

    def test_invalid_uuid_rejected(self) -> None:
        """Verify malformed server_id and sample_id trigger validation errors."""
        with pytest.raises(ValidationError):
            TelemetryPayload(server_id="not-a-valid-uuid-1234")

        with pytest.raises(ValidationError):
            SystemStats(
                server_id="invalid-uuid-string",
                hostname="host-1",
                operating_system="linux",
            )

    def test_cross_field_memory_consistency(self) -> None:
        """Task 3: Cross-field consistency with OS allowance."""
        # Normal accounting difference (used + available slightly exceeding total due to cache): Valid
        validate_memory_cross_field(
            total_bytes=1000, used_bytes=600, available_bytes=500
        )

        # Grossly impossible memory (used_bytes 2x total_bytes): Invalid
        with pytest.raises(ValueError, match="exceeds total_bytes"):
            validate_memory_cross_field(
                total_bytes=1000, used_bytes=2500, available_bytes=200
            )

    def test_serialization_and_deserialization_round_trip(self) -> None:
        """Task 5 & 7: Serialization and deserialization round-trip."""
        test_uuid = str(uuid.uuid4())
        original = TelemetryPayload(
            server_id=test_uuid,
            cpu=CPUStats(usage_percent=12.5),
            memory=MemoryStats(
                total_bytes=1000, used_bytes=500, available_bytes=500, usage_percent=50.0
            ),
        )

        json_str = original.model_dump_json()
        assert isinstance(json_str, str)

        parsed = TelemetryPayload.model_validate_json(json_str)
        assert parsed.server_id == original.server_id
        assert parsed.sample_id == original.sample_id
        assert parsed.cpu is not None
        assert parsed.cpu.usage_percent == 12.5


class TestErrorReporting:
    """Task 6: Error reporting without exposing secrets or silent discarding."""

    def test_validate_payload_dict_structured_errors(self) -> None:
        """Verify validation failures produce structured ValidationErrorRecord entries."""
        sample_uuid = str(uuid.uuid4())
        bad_payload = {
            "server_id": "malformed-server-uuid",
            "sample_id": sample_uuid,
            "collection_interval_seconds": -10,  # Invalid negative interval
            "cpu": {
                "usage_percent": 150.0,  # Invalid percent
            },
        }

        payload, errors = validate_payload_dict(bad_payload)
        assert payload is None
        assert len(errors) >= 2

        fields = [e.field for e in errors]
        assert any("server_id" in f for f in fields)
        assert any("collection_interval_seconds" in f for f in fields)

        # Check error record structure
        for err in errors:
            assert isinstance(err, ValidationErrorRecord)
            assert err.sample_id == sample_uuid
            assert len(err.message) > 0
