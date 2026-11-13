"""Forecasting Output and Metadata Schemas for GreenOps ML Module (Phase 3)."""

from datetime import datetime
from typing import Dict, List
from pydantic import BaseModel, Field


class ResourceForecastPrediction(BaseModel):
    """Standardized 15-minute-ahead CPU & RAM forecast payload.

    Clearly separates latest measured telemetry from model-predicted future values.
    """

    forecast_generated_from_timestamp: datetime
    forecast_target_timestamp: datetime
    horizon_minutes: int = Field(15, ge=1)
    horizon_steps: int = Field(..., ge=1)
    sampling_interval_sec: float = Field(..., gt=0.0)
    latest_measured_cpu_pct: float = Field(..., ge=0.0)
    latest_measured_ram_gib: float = Field(..., ge=0.0)
    predicted_cpu_utilization_pct: float = Field(..., ge=0.0)
    predicted_ram_used_gib: float = Field(..., ge=0.0)
    cpu_delta_pct: float
    ram_delta_gib: float
    cpu_model_version: str
    ram_model_version: str


class ForecastingMetadata(BaseModel):
    """Persisted metadata contract for CPU and RAM Random Forest forecasters."""

    model_type: str = "RandomForestRegressor"
    cpu_model_version: str
    ram_model_version: str
    created_at: str
    dataset_name: str = "CODEF"
    experiments_used: List[str]
    target_variables: Dict[str, str]
    forecast_horizon_minutes: int = 15
    forecast_horizon_seconds: int = 900
    observed_sampling_intervals_sec: List[float]
    horizon_steps_by_interval: Dict[str, int]
    feature_names: List[str]
    split_time_ranges: Dict[str, Dict[str, object]]
    hyperparameters: Dict[str, Dict[str, object]]
    evaluation_metrics: Dict[str, object]
    preprocessing_requirements: List[str]

