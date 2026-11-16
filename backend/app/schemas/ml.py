import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RunStatus = Literal["running", "completed", "failed"]
PredictionType = Literal["forecast", "cluster"]


class TrainingRunCreate(BaseModel):
    model_name: str = Field(min_length=1, max_length=100)
    model_version: str = Field(min_length=1, max_length=50)
    dataset_size: int = Field(default=0, ge=0)
    evaluation_metrics: dict[str, Any] | None = None
    status: RunStatus = "running"


class TrainingRunUpdate(BaseModel):
    dataset_size: int | None = Field(default=None, ge=0)
    evaluation_metrics: dict[str, Any] | None = None
    status: RunStatus | None = None


class TrainingRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    model_name: str
    model_version: str
    dataset_size: int
    evaluation_metrics: dict[str, Any] | None
    status: str
    trained_at: datetime


class PredictionCreate(BaseModel):
    server_id: uuid.UUID
    model_run_id: uuid.UUID | None = None
    prediction_type: PredictionType
    predicted_cpu: float | None = Field(default=None, ge=0, le=100)
    target_timestamp: datetime | None = None
    cluster_label: str | None = Field(default=None, max_length=50)
    confidence: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def check_type_fields(self):
        if self.prediction_type == "forecast" and self.predicted_cpu is None:
            raise ValueError("predicted_cpu is required for a forecast")
        if self.prediction_type == "cluster" and not self.cluster_label:
            raise ValueError("cluster_label is required for a cluster prediction")
        return self


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: uuid.UUID
    model_run_id: uuid.UUID | None
    prediction_type: str
    predicted_cpu: float | None
    predicted_at: datetime
    target_timestamp: datetime | None
    cluster_label: str | None
    confidence: float | None