"""GreenOps Monitoring Telemetry Schemas and Formatters.

Defines strict Pydantic v2 models for CPU, Memory, Disk, and Network metrics,
along with a master payload model featuring UTC timestamps, physical boundary
validations, and a flat dictionary serializer for Pandas/CSV ingestion.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class CPUStats(BaseModel):
    """Host CPU utilization and execution characteristics."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    usage_percent: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Overall processor utilization percentage across all cores.",
    )
    per_cpu_percent: List[float] = Field(
        default_factory=list,
        description="Individual utilization percentage breakdown per logical CPU core.",
    )
    logical_cores: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of logical CPU cores available.",
    )
    physical_cores: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of physical CPU cores available.",
    )
    frequency_mhz: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Current operational CPU clock speed in Megahertz.",
    )
    context_switches: Optional[int] = Field(
        default=None,
        ge=0,
        description="Total system-wide context switches since boot.",
    )
    interrupts: Optional[int] = Field(
        default=None,
        ge=0,
        description="Total hardware interrupts serviced since boot.",
    )


class MemoryStats(BaseModel):
    """Host physical and virtual memory distribution."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    total_bytes: int = Field(
        ...,
        ge=0,
        description="Total physical RAM installed in bytes.",
    )
    available_bytes: int = Field(
        ...,
        ge=0,
        description="Memory available for allocation without swapping in bytes.",
    )
    used_bytes: int = Field(
        ...,
        ge=0,
        description="Physical RAM currently occupied in bytes.",
    )
    usage_percent: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Calculated RAM utilization percentage.",
    )
    swap_total_bytes: int = Field(
        default=0,
        ge=0,
        description="Total virtual swap memory configured in bytes.",
    )
    swap_used_bytes: int = Field(
        default=0,
        ge=0,
        description="Active virtual swap space in use in bytes.",
    )
    swap_percent: float = Field(
        default=0.0,
        ge=0.0,
        le=100.0,
        description="Calculated swap memory utilization percentage.",
    )


class DiskStats(BaseModel):
    """Storage space capacity and storage I/O metrics."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    total_bytes: int = Field(
        ...,
        ge=0,
        description="Total capacity of the evaluated storage filesystem in bytes.",
    )
    used_bytes: int = Field(
        ...,
        ge=0,
        description="Occupied storage space on filesystem in bytes.",
    )
    free_bytes: int = Field(
        ...,
        ge=0,
        description="Available storage space on filesystem in bytes.",
    )
    usage_percent: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Storage consumption percentage of the mount point.",
    )
    read_bytes: int = Field(
        default=0,
        ge=0,
        description="Cumulative bytes read from physical storage devices.",
    )
    write_bytes: int = Field(
        default=0,
        ge=0,
        description="Cumulative bytes written to physical storage devices.",
    )
    read_count: int = Field(
        default=0,
        ge=0,
        description="Cumulative disk read operation I/O count.",
    )
    write_count: int = Field(
        default=0,
        ge=0,
        description="Cumulative disk write operation I/O count.",
    )
    mount_point: str = Field(
        default="/",
        description="Target mount path (Linux root `/` or Windows drive letter `C:\\`).",
    )


class NetworkStats(BaseModel):
    """Network interface throughput and error rates."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    bytes_sent: int = Field(
        ...,
        ge=0,
        description="Total volume of outbound network traffic in bytes.",
    )
    bytes_recv: int = Field(
        ...,
        ge=0,
        description="Total volume of inbound network traffic in bytes.",
    )
    tx_throughput_bps: float = Field(
        default=0.0,
        ge=0.0,
        description="Outbound network transmission throughput in bytes per second.",
    )
    rx_throughput_bps: float = Field(
        default=0.0,
        ge=0.0,
        description="Inbound network reception throughput in bytes per second.",
    )
    packets_sent: int = Field(
        default=0,
        ge=0,
        description="Total network packets successfully transmitted.",
    )
    packets_recv: int = Field(
        default=0,
        ge=0,
        description="Total network packets successfully received.",
    )
    err_in: int = Field(
        default=0,
        ge=0,
        description="Total ingress packet transmission errors detected.",
    )
    err_out: int = Field(
        default=0,
        ge=0,
        description="Total egress packet transmission errors detected.",
    )
    drop_in: int = Field(
        default=0,
        ge=0,
        description="Total ingress packets dropped before processing.",
    )
    drop_out: int = Field(
        default=0,
        ge=0,
        description="Total egress packets dropped by network stack.",
    )


class SystemTelemetryPayload(BaseModel):
    """Unified telemetry packet encapsulating full host state at a specific instant."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    server_id: str = Field(
        ...,
        min_length=1,
        description="Unique identifier assigned to the host machine.",
    )
    timestamp_utc: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp indicating when sample collection completed.",
    )
    cpu: CPUStats = Field(
        ...,
        description="Sampled CPU utilization and execution statistics.",
    )
    memory: MemoryStats = Field(
        ...,
        description="Sampled physical and virtual memory utilization.",
    )
    disk: DiskStats = Field(
        ...,
        description="Sampled storage filesystem capacity and cumulative I/O.",
    )
    network: NetworkStats = Field(
        ...,
        description="Sampled network interface throughput and packet counters.",
    )

    @property
    def timestamp(self) -> datetime:
        """Alias returning timestamp_utc for backward compatibility."""
        return self.timestamp_utc

    def to_json(self, indent: Optional[int] = None) -> str:
        """Serialize payload into an ISO-8601 compliant JSON string.

        Args:
            indent: Optional whitespace indentation for pretty printing.

        Returns:
            str: JSON representation of the telemetry payload.
        """
        return self.model_dump_json(indent=indent)

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten telemetry attributes into a single-level dictionary.

        Transforms nested hardware models into prefixed flat keys, facilitating
        instant ingestion into Pandas DataFrames, CSV exports, or tabular stores.

        Returns:
            Dict[str, Any]: 1-dimensional key-value mapping of all metrics.
        """
        flat_map: Dict[str, Any] = {
            "server_id": self.server_id,
            "timestamp_utc": self.timestamp_utc.isoformat(),
            # CPU Metrics
            "cpu_usage_percent": self.cpu.usage_percent,
            "cpu_logical_cores": self.cpu.logical_cores,
            "cpu_physical_cores": self.cpu.physical_cores,
            "cpu_frequency_mhz": self.cpu.frequency_mhz,
            "cpu_context_switches": self.cpu.context_switches,
            "cpu_interrupts": self.cpu.interrupts,
            # Memory Metrics
            "memory_total_bytes": self.memory.total_bytes,
            "memory_available_bytes": self.memory.available_bytes,
            "memory_used_bytes": self.memory.used_bytes,
            "memory_usage_percent": self.memory.usage_percent,
            "memory_swap_total_bytes": self.memory.swap_total_bytes,
            "memory_swap_used_bytes": self.memory.swap_used_bytes,
            "memory_swap_percent": self.memory.swap_percent,
            # Disk Metrics
            "disk_mount_point": self.disk.mount_point,
            "disk_total_bytes": self.disk.total_bytes,
            "disk_used_bytes": self.disk.used_bytes,
            "disk_free_bytes": self.disk.free_bytes,
            "disk_usage_percent": self.disk.usage_percent,
            "disk_read_bytes": self.disk.read_bytes,
            "disk_write_bytes": self.disk.write_bytes,
            "disk_read_count": self.disk.read_count,
            "disk_write_count": self.disk.write_count,
            # Network Metrics
            "network_bytes_sent": self.network.bytes_sent,
            "network_bytes_recv": self.network.bytes_recv,
            "network_tx_throughput_bps": self.network.tx_throughput_bps,
            "network_rx_throughput_bps": self.network.rx_throughput_bps,
            "network_packets_sent": self.network.packets_sent,
            "network_packets_recv": self.network.packets_recv,
            "network_err_in": self.network.err_in,
            "network_err_out": self.network.err_out,
            "network_drop_in": self.network.drop_in,
            "network_drop_out": self.network.drop_out,
        }
        return flat_map

