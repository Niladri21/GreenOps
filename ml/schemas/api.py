"""FastAPI Request, Response, and Status Pydantic Schemas for GreenOps ML API (Phase 5)."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from ml.schemas.anomaly import AnomalyPrediction
from ml.schemas.workload_classification import WorkloadClusterPrediction


class ResourceTelemetryPoint(BaseModel):
    """Single CPU + RAM observation for forecasting or workload clustering (CODEF schema)."""

    timestamp: datetime
    cpu_utilization_pct: float = Field(
        ...,
        ge=0.0,
        description="CPU utilization percentage (>= 0.0; multi-core spikes > 100% permitted).",
    )
    mem_used_gib: float = Field(
        ...,
        ge=0.0,
        description="Memory used in Gibibytes (GiB).",
    )

    @field_validator("cpu_utilization_pct", "mem_used_gib")
    @classmethod
    def _validate_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Telemetry value must be finite.")
        return value


class AnomalyTelemetryPoint(BaseModel):
    """Single node KPI observation for Isolation Forest anomaly detection (AIClusterKPI schema)."""

    timestamp: datetime
    node_id: str = Field(..., min_length=1, description="Non-empty cluster node identifier.")
    cpu_utilization_pct: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="CPU utilization percentage [0.0, 100.0].",
    )
    mem_available_gb: float = Field(
        ...,
        ge=0.0,
        description="Available node memory in Gigabytes (GB).",
    )
    disk_io_wait: float = Field(
        ...,
        ge=0.0,
        description="Disk I/O wait index (>= 0.0).",
    )
    net_in_mbps: float = Field(
        ...,
        ge=0.0,
        description="Inbound network traffic in Megabytes/sec (MB/s).",
    )

    @field_validator("node_id")
    @classmethod
    def _validate_node_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("node_id must not be blank.")
        return stripped

    @field_validator("cpu_utilization_pct", "mem_available_gb", "disk_io_wait", "net_in_mbps")
    @classmethod
    def _validate_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Telemetry value must be finite.")
        return value


class ForecastRequest(BaseModel):
    """Request contract for 15-minute-ahead CPU & RAM resource forecasting."""

    history: List[ResourceTelemetryPoint] = Field(
        ...,
        min_length=2,
        description="Continuous historical observations spanning >= 300s (600s recommended).",
    )
    ram_strategy: Literal["persistence", "random_forest"] = Field(
        "persistence",
        description="Default 'persistence' carries latest measured RAM forward; 'random_forest' is experimental.",
    )
    node_id: Optional[str] = Field(
        None,
        description="Optional identifier metadata (not used as numeric model input).",
    )


class AnomalyDetectRequest(BaseModel):
    """Request contract for Isolation Forest node anomaly detection."""

    observations: List[AnomalyTelemetryPoint] = Field(
        ...,
        min_length=1,
        description="One or more node KPI observations in chronological or batch order.",
    )
    mode: Literal["global", "node_specific_experimental"] = Field(
        "global",
        description="Default 'global' uses preserved Phase 2 detector; 'node_specific_experimental' is opt-in.",
    )


class AnomalyDetectResponse(BaseModel):
    """Response envelope for anomaly detection predictions."""

    model_mode: Literal["global", "node_specific_experimental"]
    count: int = Field(..., ge=1)
    predictions: List[AnomalyPrediction]


class WorkloadClassifyRequest(BaseModel):
    """Request contract for unsupervised K-Means workload clustering."""

    history: List[ResourceTelemetryPoint] = Field(
        ...,
        min_length=2,
        description="Continuous historical CPU/RAM observations spanning >= 300s.",
    )
    return_history: bool = Field(
        False,
        description=(
            "When False, returns only the latest observation's cluster assignment. "
            "When True, returns cluster assignments strictly for usable post-warmup timestamps."
        ),
    )


class WorkloadClassifyResponse(BaseModel):
    """Response envelope preserving exact post-warmup timestamp correspondence."""

    input_observations: int = Field(..., ge=2)
    count: int = Field(..., ge=1)
    predictions: List[WorkloadClusterPrediction]
    history_note: Optional[str] = None


class ComponentStatus(BaseModel):
    """Readiness status for an individual ML subsystem."""

    loaded: bool
    artifact_available: bool
    default_mode: str
    model_version: Optional[str] = None
    experimental_enabled: bool = False
    experimental_available: bool = False
    experimental_loaded: bool = False
    error: Optional[str] = None
    experimental_error: Optional[str] = None
    details: Dict[str, object] = Field(default_factory=dict)


class MLStatusResponse(BaseModel):
    """Health and model readiness status payload for GET /api/ml/status."""

    service: str = "greenops-ml-api"
    status: Literal["healthy", "degraded"]
    runtime: Dict[str, object]
    models: Dict[str, ComponentStatus]

