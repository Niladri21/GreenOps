"""GreenOps Monitor Data Validation and Integrity Engine."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional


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


def normalize_utc_timestamp(dt: Optional[datetime]) -> datetime:
    """Normalize datetime object to timezone-aware UTC datetime."""
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
