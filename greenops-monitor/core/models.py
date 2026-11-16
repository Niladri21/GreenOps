"""GreenOps Monitor Telemetry Data Models.

Re-exports canonical telemetry schemas from `monitoring.formatters.telemetry`
to guarantee single-source-of-truth model definitions across GreenOps.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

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

from .validator import normalize_utc_timestamp


class SystemStats(BaseModel):
    """System identity, OS platform, and boot information."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    server_id: str = Field(..., min_length=1, description="Persistent host UUID.")
    hostname: str = Field(..., min_length=1, description="System network hostname.")
    operating_system: str = Field(..., min_length=1, description="OS platform (e.g. windows, linux).")
    boot_time_utc: Optional[datetime] = Field(default=None, description="Boot timestamp in UTC.")
    uptime_seconds: Optional[float] = Field(default=None, ge=0.0, description="Seconds elapsed since boot.")


class TelemetryPayload(BaseModel):
    """Master telemetry payload encapsulating system host metrics at a discrete point in time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    server_id: str = Field(..., min_length=1, description="Host server persistent UUID.")
    sample_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Unique sample event UUIDv4.")
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Sample timestamp in UTC.")
    collection_interval_seconds: int = Field(default=60, ge=1, description="Configured collection interval.")
    cpu: Optional[CPUStats] = Field(default=None, description="CPU utilization metrics.")
    memory: Optional[MemoryStats] = Field(default=None, description="Memory utilization metrics.")
    disk: Optional[DiskStats] = Field(default=None, description="Disk volume capacity metrics.")
    network: Optional[NetworkStats] = Field(default=None, description="Network throughput and counters.")
    system: Optional[SystemStats] = Field(default=None, description="Host identity and OS stats.")

    @field_validator("timestamp_utc")
    @classmethod
    def validate_utc(cls, v: datetime) -> datetime:
        return normalize_utc_timestamp(v)

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten telemetry attributes into a single-level dictionary for CSV and tabular storage."""
        flat: Dict[str, Any] = {
            "server_id": self.server_id,
            "sample_id": self.sample_id,
            "timestamp_utc": self.timestamp_utc.isoformat(),
            "collection_interval_seconds": self.collection_interval_seconds,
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


__all__ = [
    "CPUStats",
    "MemoryStats",
    "DiskStats",
    "DiskPartitionStats",
    "NetworkStats",
    "NetworkInterfaceStats",
    "SystemStats",
    "TelemetryPayload",
]
