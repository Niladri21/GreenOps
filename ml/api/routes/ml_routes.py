"""FastAPI Route Handlers for GreenOps ML Inference Service (Phase 5)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ml.api.dependencies import MLModelRegistry
from ml.schemas.api import (
    AnomalyDetectRequest,
    AnomalyDetectResponse,
    ForecastRequest,
    MLStatusResponse,
    WorkloadClassifyRequest,
    WorkloadClassifyResponse,
)
from ml.schemas.forecasting import ResourceForecastPrediction

ml_router = APIRouter(prefix="/api/ml", tags=["GreenOps ML Inference"])


def _get_registry(request: Request) -> MLModelRegistry:
    return request.app.state.ml_registry


@ml_router.get("/status", response_model=MLStatusResponse)
def get_ml_status(request: Request) -> MLStatusResponse:
    """Report actual availability and load status of default and experimental models."""
    return _get_registry(request).get_status()


@ml_router.post("/predict", response_model=ResourceForecastPrediction)
def predict_resource_usage(
    payload: ForecastRequest,
    request: Request,
) -> ResourceForecastPrediction:
    """Predict CPU & RAM 15 minutes ahead (CPU Random Forest + RAM persistence default)."""
    result = _get_registry(request).predict_forecast(payload)
    return ResourceForecastPrediction(**result)


@ml_router.post("/detect-anomaly", response_model=AnomalyDetectResponse)
def detect_anomalies(
    payload: AnomalyDetectRequest,
    request: Request,
) -> AnomalyDetectResponse:
    """Detect node telemetry anomalies using global Isolation Forest by default."""
    result = _get_registry(request).detect_anomalies(payload)
    return AnomalyDetectResponse(**result)


@ml_router.post("/classify", response_model=WorkloadClassifyResponse)
def classify_workload(
    payload: WorkloadClassifyRequest,
    request: Request,
) -> WorkloadClassifyResponse:
    """Assign telemetry windows to unsupervised K-Means workload clusters."""
    result = _get_registry(request).classify_workload(payload)
    return WorkloadClassifyResponse(**result)

