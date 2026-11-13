"""
Telemetry and Data Contract Schemas for GreenOps ML Module.
Defines Pydantic models for validated data interchange across adapters,
features, and model serving.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class NodeTelemetryRecord(BaseModel):
    """Normalized telemetry record for a single compute node at a timestamp."""
    timestamp: datetime
    node_id: str
    cpu_utilization_pct: float = Field(..., ge=0.0, le=100.0, description="CPU utilization percentage [0-100]")
    mem_available_gb: float = Field(..., ge=0.0, description="Available memory in Gigabytes (GB)")
    disk_io_wait: float = Field(..., ge=0.0, description="Disk I/O wait / activity index")
    net_in_mbps: float = Field(..., ge=0.0, description="Inbound network traffic in Megabytes/sec (MB/s)")
    is_anomaly: Optional[int] = Field(None, description="Binary anomaly indicator (0=normal, 1=anomaly)")
    event_id: Optional[str] = Field(None, description="Event classification or workload tag")


class ClusterTelemetryRecord(BaseModel):
    """Cluster-wide operational telemetry record."""
    timestamp: datetime
    pending_pods: float = Field(..., ge=0.0, description="Number of pending pods/tasks")
    api_latency_ms: float = Field(..., ge=0.0, description="Cluster API server latency in milliseconds")
    restarts: float = Field(..., ge=0.0, description="Pod or container restart counter")


class CODEFRecord(BaseModel):
    """Single observation from CODEF Kubernetes stress and benchmark runs."""
    timestamp: datetime
    experiment: str = Field(..., description="Experiment 1, 2, or 3")
    worker_id: str = Field(..., description="Node or worker identifier")
    cni: Optional[str] = Field(None, description="Container Network Interface (calico, flannel, etc.)")
    workload_type: str = Field(..., description="Workload profile (idle, stress-ng, pod-scaling, etc.)")
    is_idle: bool = Field(False, description="True if idle baseline measurement")
    cpu_utilization_pct: Optional[float] = Field(None, ge=0.0, le=100.0, description="CPU busy user percentage")
    cpu_idle_pct: Optional[float] = Field(None, ge=0.0, le=100.0, description="CPU idle percentage")
    mem_used_gib: Optional[float] = Field(None, ge=0.0, description="Memory used in GiB")
    mem_free_gib: Optional[float] = Field(None, ge=0.0, description="Memory free in GiB")
    sampling_interval_sec: float = Field(..., description="Actual observed sampling interval in seconds")


class DatasetMetadata(BaseModel):
    """Metadata summary of an ingested and cleaned dataset."""
    dataset_name: str
    source_path: str
    total_files: int
    total_records: int
    sampling_interval_sec: float
    time_range_start: datetime
    time_range_end: datetime
    columns: List[str]
    measurement_units: Dict[str, str]
    cleaning_operations: List[str]
    known_limitations: List[str]

