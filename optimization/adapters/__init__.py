"""Telemetry adapters for cloud and on-premises infrastructure (`optimization.adapters`)."""

from .cloud_adapter import normalize_cloud_telemetry
from .onprem_adapter import normalize_onprem_telemetry

__all__ = [
    "normalize_cloud_telemetry",
    "normalize_onprem_telemetry",
]

