"""GreenOps Monitoring Telemetry Schemas, Discovery Models, and Collector Results.

Defines strict Pydantic v2 models for:
1. Multi-source Resource Discovery (DiscoveredResource)
2. Standardized Collector Results (CollectorResult, CollectorErrorRecord, CollectorErrorCategory)
3. Hardware-specific metric payloads (CPUStats, MemoryStats, DiskStats, DiskPartitionStats,
   NetworkStats, NetworkInterfaceStats, HardwareStats)
4. Master host telemetry aggregation (SystemTelemetryPayload) with provenance and
   Pandas/CSV serialization helpers.
"""

from __future__ import annotations

import math
import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProviderType(str, Enum):
    """Supported infrastructure platform providers."""

    AWS = "aws"
    ONPREM = "onprem"
    LOCAL = "local"
    AZURE = "azure"
    GCP = "gcp"


class EnvironmentType(str, Enum):
    """Infrastructure environment classifications."""

    CLOUD = "cloud"
    ONPREMISES = "onpremises"


class CollectorErrorCategory(str, Enum):
    """Standardized error categories for all GreenOps collectors."""

    DISCOVERY_ERROR = "DISCOVERY_ERROR"
    COLLECTION_ERROR = "COLLECTION_ERROR"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RESOURCE_UNAVAILABLE = "RESOURCE_UNAVAILABLE"
    AUTHENTICATION_ERROR = "AUTHENTICATION_ERROR"
    PERMISSION_ERROR = "PERMISSION_ERROR"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    TIMEOUT_ERROR = "TIMEOUT_ERROR"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


class CollectorErrorRecord(BaseModel):
    """Structured error record capturing individual resource failures without halting batches."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_code: CollectorErrorCategory = Field(
        ...,
        description="Standardized error category classification.",
    )
    collector_name: str = Field(
        ...,
        min_length=1,
        description="Name of the reporting collector.",
    )
    resource_id: Optional[str] = Field(
        default=None,
        description="Identifier of the specific resource that encountered the error, if known.",
    )
    message: str = Field(
        ...,
        min_length=1,
        description="Sanitized diagnostic message (must never expose raw credentials).",
    )
    retryable: bool = Field(
        default=False,
        description="Whether this fault is expected to resolve upon immediate or subsequent retry.",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp when the error occurred.",
    )


class DiscoveredResource(BaseModel):
    """Standardized representation of an infrastructure monitoring target."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    resource_id: str = Field(
        ...,
        min_length=1,
        description="Canonical identifier (persistent UUID for on-prem; provider ID like 'i-xxx' for AWS).",
    )
    resource_type: str = Field(
        ...,
        min_length=1,
        description="Resource type classification (e.g. 'physical_server', 'virtual_machine', 'ec2_instance').",
    )
    source: str = Field(
        ...,
        min_length=1,
        description="Infrastructure tier (e.g. 'on_prem', 'cloud', 'vm').",
    )
    provider: str = Field(
        ...,
        min_length=1,
        description="Underlying platform provider (e.g. 'local', 'aws', 'azure', 'gcp').",
    )
    resource_name: str = Field(
        ...,
        min_length=1,
        description="Human-readable resource label or hostname.",
    )
    hostname: Optional[str] = Field(
        default=None,
        description="Network hostname where applicable (must not be used as AWS primary identity).",
    )
    region: Optional[str] = Field(
        default=None,
        description="Geographic region or availability zone where applicable (e.g. 'ap-south-1').",
    )
    environment: Optional[str] = Field(
        default=None,
        description="Infrastructure environment classification ('cloud' or 'onpremises').",
    )
    instance_type: Optional[str] = Field(
        default=None,
        description="Compute sizing tier where applicable (e.g. 't3.micro', 'm5.large').",
    )
    operating_system: Optional[str] = Field(
        default=None,
        description="Operating system family where applicable (e.g. 'windows', 'linux').",
    )
    status: Optional[str] = Field(
        default="healthy",
        description="Operational health status (e.g. 'running', 'stopped', 'healthy', 'unknown').",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary provider-specific metadata (e.g. instance_type, tags, hypervisor).",
    )

    def validate_resource_identity(self) -> Tuple[bool, Optional[str]]:
        """Validate resource identifier against platform rules."""
        clean_id = self.resource_id.strip() if self.resource_id else ""
        if not clean_id:
            return False, "Resource identifier cannot be empty."
        if self.provider.lower() in ("aws", "cloud") and self.resource_type in ("ec2_instance", "virtual_machine"):
            if not re.match(r"^i-[0-9a-f]{8,17}$", clean_id):
                return False, f"Invalid AWS EC2 instance ID '{clean_id}'. Expected format '^i-[0-9a-f]{{8,17}}$'."
        return True, None


class CollectorResult(BaseModel):
    """Standardized envelope emitted by every GreenOps collector execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    collector_name: str = Field(
        ...,
        min_length=1,
        description="Name of the reporting collector.",
    )
    source: str = Field(
        ...,
        min_length=1,
        description="Infrastructure tier (e.g. 'on_prem', 'cloud', 'vm').",
    )
    provider: str = Field(
        ...,
        min_length=1,
        description="Underlying platform provider (e.g. 'local', 'aws').",
    )
    resource_id: str = Field(
        ...,
        min_length=1,
        description="Canonical identifier of the monitored resource.",
    )
    collected_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp when metric extraction occurred.",
    )
    status: str = Field(
        ...,
        description="Collection status outcome: 'success', 'partial', or 'error'.",
    )
    metrics: Dict[str, Any] = Field(
        default_factory=dict,
        description="Schema-validated hardware or cloud metrics dictionary.",
    )
    errors: List[CollectorErrorRecord] = Field(
        default_factory=list,
        description="List of resource-level errors or sensor absence records.",
    )

    def to_json(self, indent: Optional[int] = None) -> str:
        """Serialize collector result into an ISO-8601 compliant JSON string."""
        return self.model_dump_json(indent=indent)


class CPUStats(BaseModel):
    """Host CPU utilization and execution characteristics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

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
    architecture: Optional[str] = Field(
        default=None,
        description="CPU instruction set architecture (e.g. 'x86_64', 'ARM64').",
    )


class MemoryStats(BaseModel):
    """Host physical and virtual memory distribution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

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
        description="Overall physical memory consumption percentage.",
    )
    swap_total_bytes: Optional[int] = Field(
        default=None,
        ge=0,
        description="Total configured virtual swap space in bytes (None if unavailable).",
    )
    swap_used_bytes: Optional[int] = Field(
        default=None,
        ge=0,
        description="Virtual swap space currently occupied in bytes (None if unavailable).",
    )
    swap_percent: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Calculated swap memory utilization percentage (None if unavailable).",
    )


class DiskPartitionStats(BaseModel):
    """Storage space capacity metrics for a specific mounted volume."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    device: str = Field(
        ...,
        min_length=1,
        description="Device identifier or drive letter (e.g. 'C:\\' or '/dev/sda1').",
    )
    mount_point: str = Field(
        ...,
        min_length=1,
        description="Filesystem mount path (e.g. 'C:\\', '/', '/data').",
    )
    fstype: Optional[str] = Field(
        default=None,
        description="Filesystem format type (e.g. 'NTFS', 'ext4', 'apfs').",
    )
    total_bytes: int = Field(
        ...,
        ge=0,
        description="Total capacity of this volume in bytes.",
    )
    used_bytes: int = Field(
        ...,
        ge=0,
        description="Occupied storage space on this volume in bytes.",
    )
    free_bytes: int = Field(
        ...,
        ge=0,
        description="Available storage space on this volume in bytes.",
    )
    usage_percent: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Storage capacity utilization percentage of this volume.",
    )
    opts: Optional[str] = Field(
        default=None,
        description="Mount options or flags where applicable (e.g. 'rw,relatime').",
    )


class DiskStats(BaseModel):
    """Storage space capacity and storage I/O metrics.

    Preserves single-volume capacity fields for backward compatibility while
    providing a full multi-partition breakdown via `partitions`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_bytes: int = Field(
        ...,
        ge=0,
        description="Total capacity of primary evaluated storage volume in bytes.",
    )
    used_bytes: int = Field(
        ...,
        ge=0,
        description="Occupied storage space on primary filesystem in bytes.",
    )
    free_bytes: int = Field(
        ...,
        ge=0,
        description="Available storage space on primary filesystem in bytes.",
    )
    usage_percent: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Storage consumption percentage of primary mount point.",
    )
    read_bytes: int = Field(
        default=0,
        ge=0,
        description="Cumulative bytes read across physical storage devices.",
    )
    write_bytes: int = Field(
        default=0,
        ge=0,
        description="Cumulative bytes written across physical storage devices.",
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
        description="Target primary mount path (e.g. Linux '/' or Windows 'C:\\').",
    )
    device: Optional[str] = Field(
        default=None,
        description="Underlying primary block device or drive letter.",
    )
    fstype: Optional[str] = Field(
        default=None,
        description="Primary filesystem type.",
    )
    partitions: List[DiskPartitionStats] = Field(
        default_factory=list,
        description="Capacity metrics across all accessible mounted partitions.",
    )


class NetworkInterfaceStats(BaseModel):
    """Throughput and packet counters for an individual network interface."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    interface_name: str = Field(
        ...,
        min_length=1,
        description="Network adapter name (e.g. 'eth0', 'Wi-Fi', 'Ethernet').",
    )
    bytes_sent: int = Field(
        ...,
        ge=0,
        description="Cumulative outbound network traffic in bytes.",
    )
    bytes_recv: int = Field(
        ...,
        ge=0,
        description="Cumulative inbound network traffic in bytes.",
    )
    packets_sent: int = Field(
        default=0,
        ge=0,
        description="Total packets transmitted on this interface.",
    )
    packets_recv: int = Field(
        default=0,
        ge=0,
        description="Total packets received on this interface.",
    )
    err_in: int = Field(
        default=0,
        ge=0,
        description="Ingress transmission errors detected on this interface.",
    )
    err_out: int = Field(
        default=0,
        ge=0,
        description="Egress transmission errors detected on this interface.",
    )
    drop_in: int = Field(
        default=0,
        ge=0,
        description="Ingress packets dropped on this interface.",
    )
    drop_out: int = Field(
        default=0,
        ge=0,
        description="Egress packets dropped on this interface.",
    )
    tx_throughput_bps: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Transmission throughput in bytes/second (None on initial cycle).",
    )
    rx_throughput_bps: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Reception throughput in bytes/second (None on initial cycle).",
    )
    total_throughput_bps: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total combined throughput in bytes/second (None on initial cycle).",
    )
    is_up: Optional[bool] = Field(
        default=None,
        description="Operational link state of the network interface.",
    )
    speed_mbps: Optional[int] = Field(
        default=None,
        ge=0,
        description="NIC hardware speed in Megabits per second if queryable.",
    )


class NetworkStats(BaseModel):
    """System-wide network traffic and per-interface metrics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bytes_sent: int = Field(
        ...,
        ge=0,
        description="Total volume of outbound network traffic across interfaces in bytes.",
    )
    bytes_recv: int = Field(
        ...,
        ge=0,
        description="Total volume of inbound network traffic across interfaces in bytes.",
    )
    tx_throughput_bps: Optional[float] = Field(
        default=0.0,
        ge=0.0,
        description="Outbound network transmission throughput in bytes per second.",
    )
    rx_throughput_bps: Optional[float] = Field(
        default=0.0,
        ge=0.0,
        description="Inbound network reception throughput in bytes per second.",
    )
    total_throughput_bps: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Combined total throughput in bytes per second.",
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
    interfaces: List[NetworkInterfaceStats] = Field(
        default_factory=list,
        description="Detailed telemetry breakdown for each monitored network adapter.",
    )


class HardwareStats(BaseModel):
    """Static hardware configuration and system inventory metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hostname: str = Field(
        ...,
        min_length=1,
        description="System host node name.",
    )
    operating_system: str = Field(
        ...,
        min_length=1,
        description="OS platform name (e.g. 'Windows', 'Linux').",
    )
    os_version: Optional[str] = Field(
        default=None,
        description="Operating system release and kernel build details.",
    )
    machine_arch: Optional[str] = Field(
        default=None,
        description="Hardware machine architecture (e.g. 'AMD64', 'x86_64', 'aarch64').",
    )
    processor: Optional[str] = Field(
        default=None,
        description="Processor model name or brand string.",
    )
    physical_cores: Optional[int] = Field(
        default=None,
        ge=1,
        description="Physical processor cores count.",
    )
    logical_cores: Optional[int] = Field(
        default=None,
        ge=1,
        description="Logical CPU threads count.",
    )
    frequency_mhz: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Baseline or current CPU clock frequency in MHz.",
    )
    total_memory_bytes: Optional[int] = Field(
        default=None,
        ge=0,
        description="Total installed physical RAM in bytes.",
    )
    disk_inventory: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Discovered storage partitions and mount points inventory.",
    )
    network_inventory: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Discovered network interfaces and MAC/IP address inventory.",
    )
    virtualization: Optional[str] = Field(
        default=None,
        description="Best-effort virtualization hypervisor or container detection (e.g. 'kvm', 'vmware', 'wsl').",
    )
    boot_time_utc: Optional[datetime] = Field(
        default=None,
        description="Host system boot timestamp in UTC.",
    )


class SystemTelemetryPayload(BaseModel):
    """Unified telemetry packet encapsulating full host state at a specific instant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    server_id: str = Field(
        ...,
        min_length=1,
        description="Unique identifier assigned to the host machine.",
    )
    sample_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Globally unique sample identifier (UUIDv4) for this collection event.",
    )
    timestamp_utc: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp indicating when sample collection completed.",
    )
    hostname: Optional[str] = Field(
        default=None,
        description="Host machine network node name.",
    )
    operating_system: Optional[str] = Field(
        default=None,
        description="Host operating system platform (e.g. 'windows', 'linux').",
    )
    collection_interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Configured collection interval frequency in seconds.",
    )
    source: str = Field(
        default="on_prem",
        description="Infrastructure tier ('on_prem', 'cloud', 'vm').",
    )
    cpu: Optional[CPUStats] = Field(
        default=None,
        description="Sampled CPU utilization and execution statistics.",
    )
    memory: Optional[MemoryStats] = Field(
        default=None,
        description="Sampled physical and virtual memory utilization.",
    )
    disk: Optional[DiskStats] = Field(
        default=None,
        description="Sampled storage filesystem capacity and cumulative I/O.",
    )
    network: Optional[NetworkStats] = Field(
        default=None,
        description="Sampled network interface throughput and packet counters.",
    )
    hardware: Optional[HardwareStats] = Field(
        default=None,
        description="Cached static hardware configuration and inventory metadata.",
    )

    @property
    def timestamp(self) -> datetime:
        """Alias returning timestamp_utc for backward compatibility."""
        return self.timestamp_utc

    def to_json(self, indent: Optional[int] = None) -> str:
        """Serialize payload into an ISO-8601 compliant JSON string."""
        return self.model_dump_json(indent=indent)

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten telemetry attributes into a single-level dictionary.

        Transforms nested hardware models into prefixed flat keys, facilitating
        instant ingestion into Pandas DataFrames, CSV exports, or tabular stores.
        Guarantees that all canonical 34 CSV export keys are present alongside
        top-level provenance metadata.

        Returns:
            Dict[str, Any]: 1-dimensional key-value mapping of all metrics.
        """
        flat_map: Dict[str, Any] = {
            "server_id": self.server_id,
            "sample_id": self.sample_id,
            "timestamp_utc": self.timestamp_utc.isoformat(),
            "hostname": self.hostname,
            "operating_system": self.operating_system,
            "collection_interval_seconds": self.collection_interval_seconds,
            "source": self.source,
            # CPU Metrics
            "cpu_usage_percent": self.cpu.usage_percent if self.cpu else None,
            "cpu_logical_cores": self.cpu.logical_cores if self.cpu else None,
            "cpu_physical_cores": self.cpu.physical_cores if self.cpu else None,
            "cpu_frequency_mhz": self.cpu.frequency_mhz if self.cpu else None,
            "cpu_context_switches": self.cpu.context_switches if self.cpu else None,
            "cpu_interrupts": self.cpu.interrupts if self.cpu else None,
            # Memory Metrics
            "memory_total_bytes": self.memory.total_bytes if self.memory else None,
            "memory_available_bytes": self.memory.available_bytes if self.memory else None,
            "memory_used_bytes": self.memory.used_bytes if self.memory else None,
            "memory_usage_percent": self.memory.usage_percent if self.memory else None,
            "memory_swap_total_bytes": self.memory.swap_total_bytes if self.memory else None,
            "memory_swap_used_bytes": self.memory.swap_used_bytes if self.memory else None,
            "memory_swap_percent": self.memory.swap_percent if self.memory else None,
            # Disk Metrics (Primary mount point)
            "disk_mount_point": self.disk.mount_point if self.disk else None,
            "disk_total_bytes": self.disk.total_bytes if self.disk else None,
            "disk_used_bytes": self.disk.used_bytes if self.disk else None,
            "disk_free_bytes": self.disk.free_bytes if self.disk else None,
            "disk_usage_percent": self.disk.usage_percent if self.disk else None,
            "disk_read_bytes": self.disk.read_bytes if self.disk else None,
            "disk_write_bytes": self.disk.write_bytes if self.disk else None,
            "disk_read_count": self.disk.read_count if self.disk else None,
            "disk_write_count": self.disk.write_count if self.disk else None,
            # Network Metrics (Aggregate)
            "network_bytes_sent": self.network.bytes_sent if self.network else None,
            "network_bytes_recv": self.network.bytes_recv if self.network else None,
            "network_tx_throughput_bps": self.network.tx_throughput_bps if self.network else None,
            "network_rx_throughput_bps": self.network.rx_throughput_bps if self.network else None,
            "network_packets_sent": self.network.packets_sent if self.network else None,
            "network_packets_recv": self.network.packets_recv if self.network else None,
            "network_err_in": self.network.err_in if self.network else None,
            "network_err_out": self.network.err_out if self.network else None,
            "network_drop_in": self.network.drop_in if self.network else None,
            "network_drop_out": self.network.drop_out if self.network else None,
        }
        return flat_map

    def to_normalized_agent_dict(self) -> Dict[str, Any]:
        """Convert payload into standard normalized agent JSON structure.

        Produces:
        {
          "agent_id": "unique-agent-id",
          "hostname": "system-hostname",
          "timestamp": "ISO-8601-UTC",
          "agent_version": "1.0.0",
          "system": {},
          "cpu": {},
          "memory": {},
          "disk": {},
          "network": {}
        }
        """
        agent_version = "1.0.0"
        try:
            from monitoring.config.settings import settings
            agent_version = getattr(settings, "agent_version", "1.0.0")
        except Exception:
            pass

        return {
            "agent_id": self.server_id,
            "hostname": self.hostname,
            "timestamp": self.timestamp_utc.isoformat(),
            "agent_version": agent_version,
            "system": self.hardware.model_dump(mode="json") if self.hardware else {},
            "cpu": self.cpu.model_dump(mode="json") if self.cpu else {},
            "memory": self.memory.model_dump(mode="json") if self.memory else {},
            "disk": self.disk.model_dump(mode="json") if self.disk else {},
            "network": self.network.model_dump(mode="json") if self.network else {},
        }

    def to_backend_metric_dict(self) -> Dict[str, Any]:
        """Convert payload into backend MetricCreate format for POST /api/v1/monitoring/metrics."""
        # Ensure server_id is formatted as a valid UUID string
        clean_server_id = self.server_id
        try:
            clean_server_id = str(uuid.UUID(self.server_id))
        except (ValueError, AttributeError):
            # Derive deterministic UUIDv5 from server_id string if non-standard
            clean_server_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, self.server_id or "localhost"))

        tx_bps = (self.network.tx_throughput_bps or 0.0) if self.network else 0.0
        rx_bps = (self.network.rx_throughput_bps or 0.0) if self.network else 0.0

        return {
            "server_id": clean_server_id,
            "timestamp": self.timestamp_utc.isoformat(),
            "cpu_usage": round(self.cpu.usage_percent, 2) if self.cpu and self.cpu.usage_percent is not None else 0.0,
            "memory_usage": round(self.memory.usage_percent, 2) if self.memory and self.memory.usage_percent is not None else 0.0,
            "disk_usage": round(self.disk.usage_percent, 2) if self.disk and self.disk.usage_percent is not None else 0.0,
            "network_upload_mbps": round(tx_bps / 1_000_000.0, 4),
            "network_download_mbps": round(rx_bps / 1_000_000.0, 4),
            "source": "actual",
        }


class MetricQualityStatus(str, Enum):
    """Data quality and validity classification for normalized telemetry metrics."""

    VALID = "VALID"
    MISSING = "MISSING"
    INVALID = "INVALID"
    STALE = "STALE"
    ESTIMATED = "ESTIMATED"
    NOT_SUPPORTED = "NOT_SUPPORTED"


class MetricQuality(BaseModel):
    """Quality metadata and diagnostic attributes for an individual metric observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: MetricQualityStatus = Field(
        ...,
        description="Standardized quality classification (VALID, MISSING, INVALID, STALE, ESTIMATED, NOT_SUPPORTED).",
    )
    reason: Optional[str] = Field(
        default=None,
        description="Diagnostic explanation when status is not VALID.",
    )
    quality_flags: List[str] = Field(
        default_factory=list,
        description="Diagnostic flags (e.g. 'nan_detected', 'rate_estimated', 'threshold_exceeded').",
    )


class ResourceIdentity(BaseModel):
    """Standardized representation of an infrastructure monitoring target resource."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    resource_id: str = Field(
        ...,
        min_length=1,
        description="Canonical identifier (persistent UUID for on-prem; provider ID like 'i-xxx' for AWS).",
    )
    resource_type: str = Field(
        ...,
        min_length=1,
        description="Resource type classification (e.g. 'physical_server', 'virtual_machine', 'ec2_instance').",
    )
    source: str = Field(
        ...,
        min_length=1,
        description="Infrastructure tier (e.g. 'on_prem', 'cloud', 'vm').",
    )
    provider: str = Field(
        ...,
        min_length=1,
        description="Underlying platform provider (e.g. 'local', 'aws', 'azure', 'gcp', 'onprem').",
    )
    resource_name: str = Field(
        ...,
        min_length=1,
        description="Human-readable resource label or hostname.",
    )
    hostname: Optional[str] = Field(
        default=None,
        description="Network hostname where applicable (must not be used as AWS primary identity).",
    )
    region: Optional[str] = Field(
        default=None,
        description="Geographic cloud region or datacenter zone where applicable (e.g. 'ap-south-1').",
    )
    environment: Optional[str] = Field(
        default=None,
        description="Infrastructure environment classification ('cloud' or 'onpremises').",
    )
    instance_type: Optional[str] = Field(
        default=None,
        description="Compute sizing tier where applicable (e.g. 't3.micro', 'm5.large').",
    )
    operating_system: Optional[str] = Field(
        default=None,
        description="Operating system family where applicable (e.g. 'windows', 'linux').",
    )
    status: Optional[str] = Field(
        default="healthy",
        description="Operational health status (e.g. 'running', 'stopped', 'healthy', 'unknown').",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Structured provider metadata.",
    )

    def validate_resource_identity(self) -> Tuple[bool, Optional[str]]:
        """Validate resource identifier against platform rules."""
        clean_id = self.resource_id.strip() if self.resource_id else ""
        if not clean_id:
            return False, "Resource identifier cannot be empty."
        if self.provider.lower() in ("aws", "cloud") and self.resource_type in ("ec2_instance", "virtual_machine"):
            if not re.match(r"^i-[0-9a-f]{8,17}$", clean_id):
                return False, f"Invalid AWS EC2 instance ID '{clean_id}'. Expected format '^i-[0-9a-f]{{8,17}}$'."
        return True, None


class NormalizedMetric(BaseModel):
    """Canonical standardized metric observation adhering to the universal GreenOps schema."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: str = Field(
        ...,
        min_length=1,
        description="Canonical standardized metric identifier (e.g. 'cpu_utilization_percent').",
    )
    value: Optional[float] = Field(
        default=None,
        description="Normalized measurement value. Set to None if missing, unsupported, or invalid.",
    )
    unit: str = Field(
        ...,
        min_length=1,
        description="Standardized measurement unit (e.g. 'percent', 'bytes', 'bytes_per_second').",
    )
    observed_at: datetime = Field(
        ...,
        description="UTC timestamp representing the actual observation period from the provider.",
    )
    dimensions: Dict[str, str] = Field(
        default_factory=dict,
        description="Metric dimensions or tags (e.g. {'device': 'sda1', 'interface': 'eth0'}).",
    )
    quality: MetricQuality = Field(
        ...,
        description="Data quality, validation status, and diagnostic flags.",
    )

    @field_validator("value")
    @classmethod
    def validate_numeric_value(cls, v: Optional[float]) -> Optional[float]:
        """Reject NaN and Infinity to prevent poisoned numbers from silently passing into datasets."""
        if v is not None:
            if math.isnan(v) or math.isinf(v):
                raise ValueError("NormalizedMetric value cannot be NaN or Infinity. Set value=None and record diagnostic in quality.")
        return v


class NormalizedTelemetry(BaseModel):
    """Universal canonical telemetry container standardizing measurements across all providers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(
        default="1.0.0",
        description="Semantic version of the GreenOps telemetry schema contract.",
    )
    sample_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Globally unique UUIDv4 sample identifier for this normalized collection event.",
    )
    resource: ResourceIdentity = Field(
        ...,
        description="Canonical infrastructure resource identity.",
    )
    collected_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp when telemetry was processed by GreenOps agent.",
    )
    collection_interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Collection interval frequency in seconds.",
    )
    metrics: List[NormalizedMetric] = Field(
        default_factory=list,
        description="Collection of normalized metric observations.",
    )

    def get_metric(self, name: str, dimensions: Optional[Dict[str, str]] = None) -> Optional[NormalizedMetric]:
        """Find the first metric matching the specified canonical name and optional dimensions."""
        for m in self.metrics:
            if m.metric_name == name:
                if dimensions is None or m.dimensions == dimensions:
                    return m
        return None

    def get_metric_value(self, name: str, dimensions: Optional[Dict[str, str]] = None) -> Optional[float]:
        """Retrieve the normalized float value of a metric, or None if absent or invalid."""
        m = self.get_metric(name, dimensions=dimensions)
        return m.value if m and m.quality.status == MetricQualityStatus.VALID else None

    def to_json(self, indent: Optional[int] = None) -> str:
        """Serialize payload into an ISO-8601 compliant JSON string."""
        return self.model_dump_json(indent=indent)

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten normalized telemetry into a 1-dimensional dictionary for tabular ingestion.

        Maps canonical metrics and resource identity fields into top-level keys.
        """
        flat: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "sample_id": self.sample_id,
            "resource_id": self.resource.resource_id,
            "resource_type": self.resource.resource_type,
            "source": self.resource.source,
            "provider": self.resource.provider,
            "resource_name": self.resource.resource_name,
            "hostname": self.resource.hostname,
            "region": self.resource.region,
            "collected_at": self.collected_at.isoformat(),
            "collection_interval_seconds": self.collection_interval_seconds,
        }
        for m in self.metrics:
            dim_suffix = f"_{m.dimensions['device']}" if "device" in m.dimensions else ""
            key = f"{m.metric_name}{dim_suffix}"
            flat[key] = m.value
        return flat

    def to_common_payload(self, collection_method: str = "greenops_normalizer") -> CommonTelemetryPayload:
        """Convert NormalizedTelemetry into the universal CommonTelemetryPayload format."""
        metrics: Dict[str, Optional[float]] = {}
        quality: Dict[str, MetricQuality] = {}
        for m in self.metrics:
            metrics[m.metric_name] = m.value
            quality[m.metric_name] = m.quality

        return CommonTelemetryPayload(
            resource_id=self.resource.resource_id,
            timestamp=self.collected_at,
            source=self.resource.source,
            collection_method=collection_method,
            interval_seconds=self.collection_interval_seconds,
            metrics=metrics,
            quality=quality,
            sample_id=self.sample_id,
        )


class CommonTelemetryPayload(BaseModel):
    """Universal ingestion telemetry payload standardizing metric observations across sources.

    Adheres to the GreenOps common architecture contract:
    {
        "resource_id": "...",
        "timestamp": "2026-11-04T10:00:00Z",
        "source": "greenops_agent",
        "collection_method": "psutil",
        "interval_seconds": 60,
        "metrics": {
            "cpu_utilization_percent": 45.2,
            "memory_utilization_percent": 68.5,
            ...
        },
        "quality": {
            "cpu_utilization_percent": {"status": "VALID", ...}
        },
        "sample_id": "..."
    }
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    resource_id: str = Field(
        ...,
        min_length=1,
        description="Canonical identifier of the monitored resource.",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp representing the observation or collection instant.",
    )
    source: str = Field(
        default="greenops_agent",
        description="Originating telemetry source tier (e.g. 'greenops_agent', 'aws_cloudwatch', 'prometheus').",
    )
    collection_method: str = Field(
        default="psutil",
        description="Collection mechanism (e.g. 'psutil', 'boto3', 'node_exporter', 'windows_exporter').",
    )
    interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Measurement aggregation or polling interval in seconds.",
    )
    metrics: Dict[str, Optional[float]] = Field(
        default_factory=dict,
        description="Key-value mapping of canonical metric names to normalized numerical values.",
    )
    quality: Dict[str, MetricQuality] = Field(
        default_factory=dict,
        description="Data quality metadata per metric observation (VALID, MISSING, INVALID, etc.).",
    )
    sample_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Globally unique sample identifier (UUIDv4) for this collection event.",
    )

    @field_validator("metrics")
    @classmethod
    def validate_metrics_no_nan_inf(cls, v: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
        for metric_name, val in v.items():
            if val is not None:
                if math.isnan(val) or math.isinf(val):
                    raise ValueError(
                        f"Metric '{metric_name}' value cannot be NaN or Infinity. "
                        "Set value=None and record diagnostic in quality."
                    )
                if ("percent" in metric_name or "_pct" in metric_name) and not (0.0 <= val <= 100.0):
                    raise ValueError(
                        f"Metric '{metric_name}' percentage value {val} is out of bounds [0.0, 100.0]."
                    )
                if (metric_name.endswith(("_bytes", "_count", "_cores", "_packets")) or "bytes_per_sec" in metric_name) and val < 0.0:
                    raise ValueError(
                        f"Metric '{metric_name}' capacity/counter value {val} cannot be negative."
                    )
        return v

    @field_validator("timestamp")
    @classmethod
    def validate_utc_timestamp(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)

    def to_json(self, indent: Optional[int] = None) -> str:
        """Serialize payload into an ISO-8601 compliant JSON string."""
        return self.model_dump_json(indent=indent)

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten telemetry attributes into a single-level dictionary."""
        flat: Dict[str, Any] = {
            "resource_id": self.resource_id,
            "sample_id": self.sample_id,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "collection_method": self.collection_method,
            "interval_seconds": self.interval_seconds,
        }
        for k, v in self.metrics.items():
            flat[k] = v
        return flat

    @classmethod
    def from_system_payload(
        cls,
        payload: SystemTelemetryPayload,
        collection_method: str = "psutil",
    ) -> CommonTelemetryPayload:
        """Construct CommonTelemetryPayload from a SystemTelemetryPayload instance."""
        metrics: Dict[str, Optional[float]] = {
            "cpu_utilization_percent": payload.cpu.usage_percent if payload.cpu else None,
            "cpu_physical_cores": float(payload.cpu.physical_cores) if (payload.cpu and payload.cpu.physical_cores is not None) else None,
            "cpu_logical_cores": float(payload.cpu.logical_cores) if (payload.cpu and payload.cpu.logical_cores is not None) else None,
            "cpu_frequency_mhz": payload.cpu.frequency_mhz if payload.cpu else None,
            "memory_total_bytes": float(payload.memory.total_bytes) if payload.memory else None,
            "memory_used_bytes": float(payload.memory.used_bytes) if payload.memory else None,
            "memory_available_bytes": float(payload.memory.available_bytes) if payload.memory else None,
            "memory_utilization_percent": payload.memory.usage_percent if payload.memory else None,
            "disk_total_bytes": float(payload.disk.total_bytes) if payload.disk else None,
            "disk_used_bytes": float(payload.disk.used_bytes) if payload.disk else None,
            "disk_free_bytes": float(payload.disk.free_bytes) if payload.disk else None,
            "disk_utilization_percent": payload.disk.usage_percent if payload.disk else None,
            "disk_read_bytes": float(payload.disk.read_bytes) if payload.disk else None,
            "disk_write_bytes": float(payload.disk.write_bytes) if payload.disk else None,
            "network_in_bytes": float(payload.network.bytes_recv) if payload.network else None,
            "network_out_bytes": float(payload.network.bytes_sent) if payload.network else None,
            "network_packets_received": float(payload.network.packets_recv) if payload.network else None,
            "network_packets_sent": float(payload.network.packets_sent) if payload.network else None,
            "network_download_bytes_per_sec": payload.network.rx_throughput_bps if payload.network else None,
            "network_upload_bytes_per_sec": payload.network.tx_throughput_bps if payload.network else None,
        }
        quality: Dict[str, MetricQuality] = {}
        for k, v in metrics.items():
            if v is not None:
                quality[k] = MetricQuality(status=MetricQualityStatus.VALID)
            else:
                quality[k] = MetricQuality(status=MetricQualityStatus.MISSING, reason="Sensor unavailable or unpopulated.")

        return cls(
            resource_id=payload.server_id,
            timestamp=payload.timestamp_utc,
            source=payload.source or "greenops_agent",
            collection_method=collection_method,
            interval_seconds=payload.collection_interval_seconds,
            metrics=metrics,
            quality=quality,
            sample_id=payload.sample_id,
        )

    @classmethod
    def from_normalized_telemetry(
        cls,
        telemetry: NormalizedTelemetry,
        collection_method: str = "greenops_normalizer",
    ) -> CommonTelemetryPayload:
        """Construct CommonTelemetryPayload from a NormalizedTelemetry instance."""
        return telemetry.to_common_payload(collection_method=collection_method)


# Wire to_common_payload onto SystemTelemetryPayload
def _system_payload_to_common_payload(
    self: SystemTelemetryPayload,
    collection_method: str = "psutil",
) -> CommonTelemetryPayload:
    return CommonTelemetryPayload.from_system_payload(self, collection_method=collection_method)

SystemTelemetryPayload.to_common_payload = _system_payload_to_common_payload  # type: ignore[attr-defined]
