"""Tests for GreenOps Monitor Core Validators."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from core.identity import validate_uuid
from core.models import CPUStats, MemoryStats, TelemetryPayload
from core.validator import (
    normalize_utc_timestamp,
    validate_no_nan_inf,
    validate_non_negative,
    validate_percentage,
)


class TestValidators:
    """Test suite for data validation rules and constraints."""

    def test_validate_percentage_valid(self) -> None:
        """Verify percentage values within [0.0, 100.0] succeed."""
        assert validate_percentage(0.0, "field") == 0.0
        assert validate_percentage(50.5, "field") == 50.5
        assert validate_percentage(100.0, "field") == 100.0
        assert validate_percentage(None, "field") is None

    def test_validate_percentage_invalid_raises_error(self) -> None:
        """Verify negative or excessive percentages raise ValueError."""
        with pytest.raises(ValueError, match="must be between 0.0 and 100.0"):
            validate_percentage(-0.1, "field")

        with pytest.raises(ValueError, match="must be between 0.0 and 100.0"):
            validate_percentage(100.1, "field")

    def test_validate_non_negative(self) -> None:
        """Verify non-negativity constraints."""
        assert validate_non_negative(0, "bytes") == 0
        assert validate_non_negative(1024, "bytes") == 1024
        assert validate_non_negative(None, "bytes") is None

        with pytest.raises(ValueError, match="cannot be negative"):
            validate_non_negative(-1, "bytes")

    def test_validate_no_nan_inf(self) -> None:
        """Verify NaN and Inf values are strictly rejected."""
        assert validate_no_nan_inf(42.0, "metric") == 42.0
        assert validate_no_nan_inf(None, "metric") is None

        with pytest.raises(ValueError, match="cannot be NaN or Infinity"):
            validate_no_nan_inf(float("nan"), "metric")

        with pytest.raises(ValueError, match="cannot be NaN or Infinity"):
            validate_no_nan_inf(float("inf"), "metric")

        with pytest.raises(ValueError, match="cannot be NaN or Infinity"):
            validate_no_nan_inf(float("-inf"), "metric")

    def test_normalize_utc_timestamp(self) -> None:
        """Verify timezone normalization enforces UTC."""
        naive = datetime(2026, 11, 16, 12, 0, 0)
        normalized = normalize_utc_timestamp(naive)
        assert normalized.tzinfo == timezone.utc

        utc_aware = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)
        assert normalize_utc_timestamp(utc_aware) == utc_aware

    def test_validate_uuid(self) -> None:
        """Verify UUIDv4 format check."""
        valid_uuid = "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"
        assert validate_uuid(valid_uuid) is True
        assert validate_uuid("invalid-uuid-string") is False
        assert validate_uuid("") is False

    def test_pydantic_payload_validation_rejects_corrupt_data(self) -> None:
        """Verify TelemetryPayload rejects invalid percentage via Pydantic."""
        with pytest.raises(ValueError):
            CPUStats(usage_percent=150.0)

        with pytest.raises(ValueError):
            MemoryStats(
                total_bytes=1000,
                used_bytes=500,
                available_bytes=500,
                usage_percent=-5.0,
            )
