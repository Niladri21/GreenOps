"""GreenOps Monitor Telemetry Data Models and Central Schema.

Re-exports canonical telemetry schemas from `monitoring.formatters.telemetry`
and enforces strict Pydantic v2 validation contracts across all collectors,
storage modules, and backend integrations.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

try:
    from monitoring.formatters.telemetry import (
        CPUStats,
        DiskPartitionStats,
        DiskStats,
        MemoryStats,
        NetworkInterfaceStats,
        NetworkStats,
    )
except ImportError:
    from formatters.telemetry import (  # type: ignore[no-redef]
        CPUStats,
        DiskPartitionStats,
        DiskStats,
        MemoryStats,
        NetworkInterfaceStats,
        NetworkStats,
    )

from .validator import (
    ValidationErrorRecord,
    normalize_utc_timestamp,
    sanitize_value_for_error,
    validate_memory_cross_field,
    validate_uuid_str,
)


class SystemStats(BaseModel):
    """System identity, OS platform, and boot information."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    server_id: str = Field(..., min_length=1, description="Persistent host UUID.")
    hostname: str = Field(..., min_length=1, description="System network hostname.")
    operating_system: str = Field(..., min_length=1, description="OS platform (e.g. windows, linux).")
    os_version: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("os_version", "operating_system_version"),
        description="Operating system release or kernel version.",
    )
    boot_time_utc: Optional[datetime] = Field(
        default=None,
        validation_alias=AliasChoices("boot_time_utc", "boot_time"),
        description="Boot timestamp in UTC.",
    )
    uptime_seconds: Optional[float] = Field(default=None, ge=0.0, description="Seconds elapsed since boot.")
    timestamp_utc: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        validation_alias=AliasChoices("timestamp_utc", "timestamp"),
        description="Current collection UTC timestamp.",
    )

    @field_validator("server_id")
    @classmethod
    def validate_server_uuid(cls, v: str) -> str:
        return validate_uuid_str(v, field_name="server_id")


class TelemetryPayload(BaseModel):
    """Master telemetry payload encapsulating system host metrics at a discrete point in time."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    server_id: str = Field(..., min_length=1, description="Host server persistent UUID.")
    sample_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique sample event UUIDv4.",
    )
    timestamp_utc: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        validation_alias=AliasChoices("timestamp_utc", "timestamp"),
        description="Sample timestamp in UTC.",
    )
    collection_interval_seconds: int = Field(
        default=60, ge=1, description="Configured collection interval in seconds."
    )
    source: str = Field(
        default="greenops-agent",
        min_length=1,
        description="Originating subsystem or monitoring source.",
    )
    cpu: Optional[CPUStats] = Field(default=None, description="CPU utilization metrics.")
    memory: Optional[MemoryStats] = Field(default=None, description="Memory utilization metrics.")
    disk: Optional[DiskStats] = Field(default=None, description="Disk volume capacity metrics.")
    network: Optional[NetworkStats] = Field(default=None, description="Network throughput and counters.")
    system: Optional[SystemStats] = Field(default=None, description="Host identity and OS stats.")

    @field_validator("server_id")
    @classmethod
    def validate_server_uuid(cls, v: str) -> str:
        return validate_uuid_str(v, field_name="server_id")

    @field_validator("sample_id")
    @classmethod
    def validate_sample_uuid(cls, v: str) -> str:
        return validate_uuid_str(v, field_name="sample_id")

    @field_validator("timestamp_utc")
    @classmethod
    def validate_utc(cls, v: datetime) -> datetime:
        return normalize_utc_timestamp(v)

    @model_validator(mode="after")
    def validate_cross_field_rules(self) -> TelemetryPayload:
        """Cross-field consistency validations."""
        if self.memory:
            validate_memory_cross_field(
                total_bytes=self.memory.total_bytes,
                used_bytes=self.memory.used_bytes,
                available_bytes=self.memory.available_bytes,
            )
        return self

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten telemetry attributes into a single-level dictionary for tabular storage."""
        flat: Dict[str, Any] = {
            "server_id": self.server_id,
            "sample_id": self.sample_id,
            "timestamp_utc": self.timestamp_utc.isoformat(),
            "collection_interval_seconds": self.collection_interval_seconds,
            "source": self.source,
            "hostname": self.system.hostname if self.system else None,
            "operating_system": self.system.operating_system if self.system else None,
            "uptime_seconds": self.system.uptime_seconds if self.system else None,
            # CPU
            "cpu_usage_percent": self.cpu.usage_percent if self.cpu else None,
            "cpu_physical_cores": self.cpu.physical_cores if self.cpu else None,
            "cpu_logical_cores": self.cpu.logical_cores if self.cpu else None,
            "cpu_frequency_mhz": self.cpu.frequency_mhz if self.cpu else None,
            # Memory
            "memory_total_bytes": self.memory.total_bytes if self.memory else None,
            "memory_used_bytes": self.memory.used_bytes if self.memory else None,
            "memory_available_bytes": self.memory.available_bytes if self.memory else None,
            "memory_usage_percent": self.memory.usage_percent if self.memory else None,
            # Disk
            "disk_total_bytes": self.disk.total_bytes if self.disk else None,
            "disk_used_bytes": self.disk.used_bytes if self.disk else None,
            "disk_free_bytes": self.disk.free_bytes if self.disk else None,
            "disk_usage_percent": self.disk.usage_percent if self.disk else None,
            "disk_mount_point": self.disk.mount_point if self.disk else None,
            # Network
            "network_bytes_sent": self.network.bytes_sent if self.network else None,
            "network_bytes_recv": self.network.bytes_recv if self.network else None,
            "network_packets_sent": self.network.packets_sent if self.network else None,
            "network_packets_recv": self.network.packets_recv if self.network else None,
            "network_tx_throughput_bps": self.network.tx_throughput_bps if self.network else None,
            "network_rx_throughput_bps": self.network.rx_throughput_bps if self.network else None,
            "network_total_throughput_bps": self.network.total_throughput_bps if self.network else None,
        }
        return flat


def validate_payload_dict(
    data: Dict[str, Any],
) -> Tuple[Optional[TelemetryPayload], List[ValidationErrorRecord]]:
    """Validate a raw payload dictionary and return structured errors if invalid.

    Args:
        data: Raw payload dictionary.

    Returns:
        Tuple[Optional[TelemetryPayload], List[ValidationErrorRecord]]:
            Validated payload (or None) and list of detailed validation failure records.
    """
    sample_id = str(data.get("sample_id", "")) if isinstance(data, dict) else None

    try:
        payload = TelemetryPayload.model_validate(data)
        return payload, []
    except ValidationError as val_err:
        records: List[ValidationErrorRecord] = []
        for err in val_err.errors():
            loc_str = ".".join(str(part) for part in err["loc"])
            input_val = sanitize_value_for_error(err.get("input"))
            records.append(
                ValidationErrorRecord(
                    field=loc_str,
                    value=input_val,
                    message=err["msg"],
                    sample_id=sample_id or None,
                )
            )
        return None, records
    except Exception as exc:
        records = [
            ValidationErrorRecord(
                field="root",
                value=None,
                message=str(exc),
                sample_id=sample_id or None,
            )
        ]
        return None, records


__all__ = [
    "CPUStats",
    "MemoryStats",
    "DiskStats",
    "DiskPartitionStats",
    "NetworkStats",
    "NetworkInterfaceStats",
    "SystemStats",
    "TelemetryPayload",
    "ValidationErrorRecord",
    "validate_payload_dict",
]
