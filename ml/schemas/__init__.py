"""
Schemas package for GreenOps ML Module.
"""

from ml.schemas.telemetry import (
    NodeTelemetryRecord,
    ClusterTelemetryRecord,
    CODEFRecord,
    DatasetMetadata,
)
from ml.schemas.anomaly import (
    AnomalyPrediction,
    AnomalyModelMetadata,
    SupportingKPIs,
    SeverityLevel,
)
from ml.schemas.forecasting import (
    ResourceForecastPrediction,
    ForecastingMetadata,
)
from ml.schemas.workload_classification import (
    WorkloadClusterPrediction,
    WorkloadClusteringMetadata,
)
from ml.schemas.api import (
    ResourceTelemetryPoint,
    AnomalyTelemetryPoint,
    ForecastRequest,
    AnomalyDetectRequest,
    AnomalyDetectResponse,
    WorkloadClassifyRequest,
    WorkloadClassifyResponse,
    ComponentStatus,
    MLStatusResponse,
)

__all__ = [
    "NodeTelemetryRecord",
    "ClusterTelemetryRecord",
    "CODEFRecord",
    "DatasetMetadata",
    "AnomalyPrediction",
    "AnomalyModelMetadata",
    "SupportingKPIs",
    "SeverityLevel",
    "ResourceForecastPrediction",
    "ForecastingMetadata",
    "WorkloadClusterPrediction",
    "WorkloadClusteringMetadata",
    "ResourceTelemetryPoint",
    "AnomalyTelemetryPoint",
    "ForecastRequest",
    "AnomalyDetectRequest",
    "AnomalyDetectResponse",
    "WorkloadClassifyRequest",
    "WorkloadClassifyResponse",
    "ComponentStatus",
    "MLStatusResponse",
]
