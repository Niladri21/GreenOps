"""Model Loading, Path Resolution, and Inference Orchestration for GreenOps ML API (Phase 5)."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from ml.inference.anomaly_predictor import AnomalyPredictor
from ml.inference.forecasting_predictor import (
    PERSISTENCE_RAM_MODEL_VERSION,
    ResourceForecaster,
)
from ml.inference.workload_predictor import WorkloadClusterPredictor
from ml.models.anomaly_detection.node_specific_isolation_forest import (
    NodeSpecificIsolationForestDetector,
)
from ml.schemas.api import (
    AnomalyDetectRequest,
    ComponentStatus,
    ForecastRequest,
    MLStatusResponse,
    WorkloadClassifyRequest,
)

logger = logging.getLogger(__name__)

# Guaranteed root anchors regardless of current working directory
# Path(__file__).resolve() -> <repo_root>/ml/api/dependencies.py
# parents[1] -> <repo_root>/ml
ML_ROOT: Path = Path(__file__).resolve().parents[1]
REPO_ROOT: Path = ML_ROOT.parent
ARTIFACTS_ROOT: Path = ML_ROOT / "artifacts"

_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s'\"]+")
_UNIX_ABS_RE = re.compile(r"(?:/[\w.\-]+){2,}")


class InvalidTelemetryError(Exception):
    """Raised when telemetry payload values fail semantic validation (HTTP 422)."""


class TelemetryHistoryError(Exception):
    """Raised when history span, cadence, or stale tail prevents safe inference (HTTP 400)."""


class ExperimentalFeatureDisabledError(Exception):
    """Raised when an opt-in experimental mode is requested while disabled (HTTP 400)."""


class ModelUnavailableError(Exception):
    """Raised when a required or enabled model artifact is unavailable/unloaded (HTTP 503)."""


def _parse_env_bool(var_name: str, default: bool = False) -> bool:
    raw = os.getenv(var_name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_artifact_path(env_var: str, default_rel_to_artifacts: Path) -> Path:
    """Resolve artifact path from optional env override or default under ml/artifacts/."""
    override = os.getenv(env_var)
    if not override:
        return ARTIFACTS_ROOT / default_rel_to_artifacts
    candidate = Path(override)
    return candidate if candidate.is_absolute() else (REPO_ROOT / candidate)


def sanitize_error_message(message: str) -> str:
    """Strip host filesystem paths from user-facing API messages."""
    cleaned = str(message)
    cleaned = cleaned.replace(str(REPO_ROOT), "<repo>")
    cleaned = cleaned.replace(str(ML_ROOT), "ml")
    cleaned = _WIN_PATH_RE.sub("<artifact-path>", cleaned)
    cleaned = _UNIX_ABS_RE.sub("<artifact-path>", cleaned)
    return cleaned.strip() or "Invalid ML inference request."


def _classify_value_error(exc: ValueError) -> Exception:
    """Map predictor/builder ValueError cleanly to 422 telemetry vs 400 history/domain error."""
    msg = str(exc)
    lower = msg.lower()
    invalid_telemetry_markers = (
        "missing required",
        "empty",
        "invalid timestamp",
        "nat/null",
        "null/nat",
        "non-numeric",
        "nan or infinite",
        "negative values",
        "values > 100%",
        "missing or empty node_id",
        "must be a pandas dataframe",
    )
    if any(marker in lower for marker in invalid_telemetry_markers):
        return InvalidTelemetryError(sanitize_error_message(msg))
    return TelemetryHistoryError(sanitize_error_message(msg))


class MLModelRegistry:
    """Lifecycle-managed predictor container with strict default vs experimental isolation."""

    def __init__(
        self,
        anomaly_model_path: Optional[Path] = None,
        node_anomaly_model_path: Optional[Path] = None,
        cpu_forecast_model_path: Optional[Path] = None,
        ram_forecast_model_path: Optional[Path] = None,
        forecast_metadata_path: Optional[Path] = None,
        kmeans_model_path: Optional[Path] = None,
        kmeans_scaler_path: Optional[Path] = None,
        kmeans_metadata_path: Optional[Path] = None,
        enable_experimental_node_if: Optional[bool] = None,
        enable_experimental_ram_rf: Optional[bool] = None,
    ) -> None:
        self.anomaly_model_path = anomaly_model_path or _resolve_artifact_path(
            "GREENOPS_ANOMALY_MODEL_PATH",
            Path("anomaly") / "isolation_forest_pipeline.joblib",
        )
        self.node_anomaly_model_path = node_anomaly_model_path or _resolve_artifact_path(
            "GREENOPS_NODE_ANOMALY_MODEL_PATH",
            Path("anomaly") / "node_specific" / "node_specific_isolation_forest.joblib",
        )
        self.cpu_forecast_model_path = cpu_forecast_model_path or _resolve_artifact_path(
            "GREENOPS_CPU_FORECAST_MODEL_PATH",
            Path("forecasting") / "cpu_forecaster.joblib",
        )
        self.ram_forecast_model_path = ram_forecast_model_path or _resolve_artifact_path(
            "GREENOPS_RAM_FORECAST_MODEL_PATH",
            Path("forecasting") / "ram_forecaster.joblib",
        )
        self.forecast_metadata_path = forecast_metadata_path or _resolve_artifact_path(
            "GREENOPS_FORECAST_METADATA_PATH",
            Path("forecasting") / "forecasting_metadata.json",
        )
        self.kmeans_model_path = kmeans_model_path or _resolve_artifact_path(
            "GREENOPS_KMEANS_MODEL_PATH",
            Path("workload_classification") / "kmeans_model.joblib",
        )
        self.kmeans_scaler_path = kmeans_scaler_path or _resolve_artifact_path(
            "GREENOPS_KMEANS_SCALER_PATH",
            Path("workload_classification") / "scaler.joblib",
        )
        self.kmeans_metadata_path = kmeans_metadata_path or _resolve_artifact_path(
            "GREENOPS_KMEANS_METADATA_PATH",
            Path("workload_classification") / "clustering_metadata.json",
        )

        self.enable_experimental_node_if = (
            enable_experimental_node_if
            if enable_experimental_node_if is not None
            else _parse_env_bool("GREENOPS_ENABLE_EXPERIMENTAL_NODE_IF", False)
        )
        self.enable_experimental_ram_rf = (
            enable_experimental_ram_rf
            if enable_experimental_ram_rf is not None
            else _parse_env_bool("GREENOPS_ENABLE_EXPERIMENTAL_RAM_RF", False)
        )

        # Default predictors (isolated state)
        self._anomaly_predictor: Optional[AnomalyPredictor] = None
        self._anomaly_error: Optional[str] = None

        self._forecaster_persistence: Optional[ResourceForecaster] = None
        self._forecast_error: Optional[str] = None

        self._cluster_predictor: Optional[WorkloadClusterPredictor] = None
        self._cluster_error: Optional[str] = None

        # Experimental predictors (strictly isolated; never affect defaults)
        self._experimental_node_detector: Optional[NodeSpecificIsolationForestDetector] = None
        self._experimental_node_error: Optional[str] = None

        self._experimental_ram_forecaster: Optional[ResourceForecaster] = None
        self._experimental_ram_error: Optional[str] = None

    def load_models(self) -> None:
        """Load required defaults independently and load experimental models only if enabled."""
        # 1. Global Isolation Forest (Default Anomaly Detection)
        try:
            predictor = AnomalyPredictor(artifact_path=str(self.anomaly_model_path))
            _ = predictor.detector
            self._anomaly_predictor = predictor
            self._anomaly_error = None
        except Exception as exc:
            logger.exception("Failed loading default global Isolation Forest detector.")
            self._anomaly_predictor = None
            self._anomaly_error = sanitize_error_message(
                f"Default anomaly model unavailable ({type(exc).__name__})."
            )

        # 2. CPU Random Forest + RAM Persistence (Default Forecasting; never requires ram_forecaster.joblib)
        try:
            forecaster = ResourceForecaster(
                cpu_model_path=str(self.cpu_forecast_model_path),
                ram_model_path=str(self.ram_forecast_model_path),
                metadata_path=str(self.forecast_metadata_path),
                ram_strategy="persistence",
            )
            _ = forecaster.cpu_model
            self._forecaster_persistence = forecaster
            self._forecast_error = None
        except Exception as exc:
            logger.exception("Failed loading default CPU forecasting model.")
            self._forecaster_persistence = None
            self._forecast_error = sanitize_error_message(
                f"Default CPU forecasting model unavailable ({type(exc).__name__})."
            )

        # 3. K-Means + StandardScaler + Metadata (Default Workload Clustering)
        try:
            if not self.kmeans_metadata_path.exists():
                raise FileNotFoundError("clustering_metadata.json missing")
            cluster_pred = WorkloadClusterPredictor(
                kmeans_path=str(self.kmeans_model_path),
                scaler_path=str(self.kmeans_scaler_path),
                metadata_path=str(self.kmeans_metadata_path),
            )
            _ = cluster_pred.clusterer
            _ = cluster_pred.metadata
            self._cluster_predictor = cluster_pred
            self._cluster_error = None
        except Exception as exc:
            logger.exception("Failed loading default workload clustering model.")
            self._cluster_predictor = None
            self._cluster_error = sanitize_error_message(
                f"Default workload clustering artifacts unavailable ({type(exc).__name__})."
            )

        # 4. Experimental Node-Specific Isolation Forest (Isolated, Opt-In)
        if self.enable_experimental_node_if:
            try:
                node_det = NodeSpecificIsolationForestDetector.load(
                    str(self.node_anomaly_model_path)
                )
                if node_det.fallback_artifact_path and not Path(node_det.fallback_artifact_path).exists():
                    if self.anomaly_model_path.exists():
                        node_det.fallback_artifact_path = str(self.anomaly_model_path)
                self._experimental_node_detector = node_det
                self._experimental_node_error = None
            except Exception as exc:
                logger.exception("Failed loading experimental node-specific Isolation Forest.")
                self._experimental_node_detector = None
                self._experimental_node_error = sanitize_error_message(
                    f"Experimental node-specific model unavailable ({type(exc).__name__})."
                )
        else:
            self._experimental_node_detector = None
            self._experimental_node_error = None

        # 5. Experimental RAM Random Forest (Isolated, Opt-In)
        if self.enable_experimental_ram_rf:
            try:
                exp_forecaster = ResourceForecaster(
                    cpu_model_path=str(self.cpu_forecast_model_path),
                    ram_model_path=str(self.ram_forecast_model_path),
                    metadata_path=str(self.forecast_metadata_path),
                    ram_strategy="random_forest",
                )
                _ = exp_forecaster.cpu_model
                _ = exp_forecaster.ram_model
                self._experimental_ram_forecaster = exp_forecaster
                self._experimental_ram_error = None
            except Exception as exc:
                logger.exception("Failed loading experimental RAM Random Forest model.")
                self._experimental_ram_forecaster = None
                self._experimental_ram_error = sanitize_error_message(
                    f"Experimental RAM RF model unavailable ({type(exc).__name__})."
                )
        else:
            self._experimental_ram_forecaster = None
            self._experimental_ram_error = None

    def get_status(self) -> MLStatusResponse:
        """Build truthful availability and readiness snapshot for GET /api/ml/status."""
        anomaly_status = ComponentStatus(
            loaded=self._anomaly_predictor is not None,
            artifact_available=self.anomaly_model_path.exists(),
            default_mode="global_isolation_forest",
            model_version=(
                self._anomaly_predictor.detector.MODEL_VERSION
                if self._anomaly_predictor is not None
                else None
            ),
            experimental_enabled=self.enable_experimental_node_if,
            experimental_available=self.node_anomaly_model_path.exists(),
            experimental_loaded=self._experimental_node_detector is not None,
            error=self._anomaly_error,
            experimental_error=self._experimental_node_error,
        )

        forecast_status = ComponentStatus(
            loaded=self._forecaster_persistence is not None,
            artifact_available=self.cpu_forecast_model_path.exists(),
            default_mode="cpu_random_forest_plus_ram_persistence",
            model_version=(
                self._forecaster_persistence.cpu_model.model_version
                if self._forecaster_persistence is not None
                else None
            ),
            experimental_enabled=self.enable_experimental_ram_rf,
            experimental_available=self.ram_forecast_model_path.exists(),
            experimental_loaded=self._experimental_ram_forecaster is not None,
            error=self._forecast_error,
            experimental_error=self._experimental_ram_error,
            details={
                "ram_strategy_default": "persistence",
                "ram_persistence_version": PERSISTENCE_RAM_MODEL_VERSION,
                "horizon_minutes": 15,
            },
        )

        kmeans_meta = (
            self._cluster_predictor.metadata if self._cluster_predictor is not None else None
        )
        cluster_status = ComponentStatus(
            loaded=self._cluster_predictor is not None,
            artifact_available=(
                self.kmeans_model_path.exists()
                and self.kmeans_scaler_path.exists()
                and self.kmeans_metadata_path.exists()
            ),
            default_mode="unsupervised_kmeans",
            model_version=(
                self._cluster_predictor.clusterer.MODEL_VERSION
                if self._cluster_predictor is not None
                else None
            ),
            error=self._cluster_error,
            details={
                "n_clusters": kmeans_meta.get("n_clusters") if kmeans_meta else None,
                "validation_p99_centroid_distance": (
                    kmeans_meta.get("validation_p99_centroid_distance") if kmeans_meta else None
                ),
            },
        )

        all_defaults_ready = (
            anomaly_status.loaded and forecast_status.loaded and cluster_status.loaded
        )

        return MLStatusResponse(
            status="healthy" if all_defaults_ready else "degraded",
            runtime={
                "recommended_workers": 1,
                "experimental_node_if_enabled": self.enable_experimental_node_if,
                "experimental_ram_rf_enabled": self.enable_experimental_ram_rf,
            },
            models={
                "anomaly_detection": anomaly_status,
                "forecasting": forecast_status,
                "workload_classification": cluster_status,
            },
        )

    def predict_forecast(self, request: ForecastRequest) -> Dict[str, Any]:
        """Run 15-minute CPU RF + RAM persistence/experimental prediction."""
        if request.ram_strategy == "random_forest":
            if not self.enable_experimental_ram_rf:
                raise ExperimentalFeatureDisabledError(
                    "Experimental RAM Random Forest forecasting is disabled; use default ram_strategy='persistence'."
                )
            if self._experimental_ram_forecaster is None:
                raise ModelUnavailableError(
                    self._experimental_ram_error or "Experimental RAM forecasting model is unavailable."
                )
            forecaster = self._experimental_ram_forecaster
        else:
            if self._forecaster_persistence is None:
                raise ModelUnavailableError(
                    self._forecast_error or "Default CPU forecasting model is unavailable."
                )
            forecaster = self._forecaster_persistence

        df = pd.DataFrame([pt.model_dump() for pt in request.history])
        try:
            return forecaster.forecast(df, ram_strategy=request.ram_strategy)
        except ValueError as exc:
            raise _classify_value_error(exc) from exc

    def detect_anomalies(self, request: AnomalyDetectRequest) -> Dict[str, Any]:
        """Run default global or opt-in experimental node-specific Isolation Forest detection."""
        df = pd.DataFrame([obs.model_dump() for obs in request.observations])

        if request.mode == "node_specific_experimental":
            if not self.enable_experimental_node_if:
                raise ExperimentalFeatureDisabledError(
                    "Experimental node-specific anomaly detection is disabled; use default mode='global'."
                )
            if self._experimental_node_detector is None:
                raise ModelUnavailableError(
                    self._experimental_node_error
                    or "Experimental node-specific anomaly model is unavailable."
                )
            try:
                preds = self._experimental_node_detector.predict_records(df)
            except ValueError as exc:
                raise _classify_value_error(exc) from exc
            return {
                "model_mode": "node_specific_experimental",
                "count": len(preds),
                "predictions": preds,
            }

        if self._anomaly_predictor is None:
            raise ModelUnavailableError(
                self._anomaly_error or "Default global anomaly detection model is unavailable."
            )
        try:
            preds = self._anomaly_predictor.predict(df)
        except ValueError as exc:
            raise _classify_value_error(exc) from exc
        return {
            "model_mode": "global",
            "count": len(preds),
            "predictions": preds,
        }

    def classify_workload(self, request: WorkloadClassifyRequest) -> Dict[str, Any]:
        """Run K-Means clustering returning latest regime or post-warmup history."""
        if self._cluster_predictor is None:
            raise ModelUnavailableError(
                self._cluster_error or "Default workload clustering model is unavailable."
            )

        df = pd.DataFrame([pt.model_dump() for pt in request.history])
        try:
            if request.return_history:
                preds = self._cluster_predictor.predict_from_history(df)
                note = (
                    "Returned predictions strictly for usable post-warmup timestamps; "
                    "initial 300s warmup observations are omitted."
                )
            else:
                preds = [self._cluster_predictor.predict_latest(df)]
                note = None
        except ValueError as exc:
            raise _classify_value_error(exc) from exc

        return {
            "input_observations": len(request.history),
            "count": len(preds),
            "predictions": preds,
            "history_note": note,
        }

