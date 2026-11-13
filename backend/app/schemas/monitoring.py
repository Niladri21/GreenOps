import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MetricCreate(BaseModel):
    server_id: uuid.UUID
    timestamp: datetime = Field(default_factory=_now)
    cpu_usage: float = Field(ge=0, le=100)
    memory_usage: float = Field(ge=0, le=100)
    disk_usage: float = Field(ge=0, le=100)
    network_upload_mbps: float = Field(default=0.0, ge=0)
    network_download_mbps: float = Field(default=0.0, ge=0)
    source: Literal["actual", "simulated"] = "actual"


class MetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: uuid.UUID
    timestamp: datetime
    cpu_usage: float
    memory_usage: float
    disk_usage: float
    network_upload_mbps: float
    network_download_mbps: float
    source: str
    created_at: datetime


class AnomalyCreate(BaseModel):
    server_id: uuid.UUID
    model_run_id: uuid.UUID | None = None
    metric_name: Literal["cpu", "ram", "disk", "network"]
    observed_value: float
    anomaly_score: float
    severity: Literal["low", "medium", "high"]


class AnomalyUpdate(BaseModel):
    status: Literal["new", "reviewed", "resolved"]


class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: uuid.UUID
    model_run_id: uuid.UUID | None
    metric_name: str
    observed_value: float
    anomaly_score: float
    severity: str
    detected_at: datetime
    status: str