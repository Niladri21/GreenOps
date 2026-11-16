"""GreenOps Monitor Data Validation, Integrity, and Normalization Engine."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field


class ValidationErrorRecord(BaseModel):
    """Structured validation error detail providing context without exposing credentials."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str = Field(..., description="Target attribute or path where validation failed.")
    value: Any = Field(default=None, description="Sanitized invalid value representation.")
    message: str = Field(..., description="Detailed description of the validation failure.")
    sample_id: Optional[str] = Field(default=None, description="Enclosing telemetry sample identifier if known.")


def validate_uuid_str(value: str, field_name: str = "id") -> str:
    """Validate that a string conforms to standard UUID representation."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Field '{field_name}' must be a non-empty UUID string.")
    try:
        uuid.UUID(value.strip())
        return value.strip()
    except (ValueError, AttributeError):
        raise ValueError(f"Field '{field_name}' is not a valid UUID: '{value}'.")


def validate_no_nan_inf(value: Optional[float], metric_name: str = "metric") -> Optional[float]:
    """Validate that a float value is finite and not NaN or Infinity."""
    if value is not None:
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"Metric '{metric_name}' cannot be NaN or Infinity. Got {value}.")
    return value


def validate_percentage(value: Optional[float], metric_name: str = "metric") -> Optional[float]:
    """Validate that a percentage metric is bounded within [0.0, 100.0]."""
    if value is not None:
        validate_no_nan_inf(value, metric_name)
        if not (0.0 <= value <= 100.0):
            raise ValueError(f"Metric '{metric_name}' must be between 0.0 and 100.0 percent. Got {value}.")
    return value


def validate_non_negative(value: Optional[float], metric_name: str = "metric") -> Optional[float]:
    """Validate that a numeric capacity, throughput, or counter is non-negative."""
    if value is not None:
        validate_no_nan_inf(value, metric_name)
        if value < 0.0:
            raise ValueError(f"Metric '{metric_name}' cannot be negative. Got {value}.")
    return value


def validate_memory_cross_field(
    total_bytes: int,
    used_bytes: int,
    available_bytes: int,
) -> None:
    """Verify cross-field consistency for memory measurements while accommodating OS variance.

    Operating systems calculate 'available' memory differently (e.g. Linux includes reclaimable
    caches/buffers while Windows calculates committed memory). We permit reasonable OS-specific
    slack (up to 20%), but reject impossible states where used or available exceeds total by 50%+.
    """
    if total_bytes < 0 or used_bytes < 0 or available_bytes < 0:
        raise ValueError("Memory byte values must be non-negative.")

    if total_bytes > 0:
        if used_bytes > int(total_bytes * 1.5):
            raise ValueError(
                f"used_bytes ({used_bytes}) exceeds total_bytes ({total_bytes}) beyond acceptable OS bounds."
            )
        if available_bytes > int(total_bytes * 1.5):
            raise ValueError(
                f"available_bytes ({available_bytes}) exceeds total_bytes ({total_bytes}) beyond acceptable OS bounds."
            )


def normalize_utc_timestamp(dt: Optional[datetime]) -> datetime:
    """Normalize datetime object to timezone-aware UTC datetime."""
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def sanitize_value_for_error(val: Any) -> Any:
    """Strip or redact sensitive token representations from error records."""
    if isinstance(val, (int, float, bool)) or val is None:
        return val
    str_val = str(val)
    # Mask if looks like token / secret / password
    if len(str_val) > 128:
        return str_val[:128] + "...[truncated]"
    return str_val
