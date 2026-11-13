"""
Isolation Forest Anomaly Detector for GreenOps ML Module.
Combines verified node KPI features, leakage-free trailing statistical deviations,
RobustScaler normalization, and scikit-learn IsolationForest with training-calibrated
severity levels.
"""

from datetime import datetime, timezone
import os
import json
from typing import Any, Dict, List, Optional
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from ml.features.anomaly_features import AnomalyFeatureBuilder
from ml.schemas.anomaly import AnomalyModelMetadata, AnomalyPrediction, SupportingKPIs


class IsolationForestDetector:
    """
    Production Isolation Forest anomaly detector for cluster node telemetry.

    Score Interpretation:
    - raw_score_samples: native scikit-learn `score_samples(X)`, roughly in [-0.85, -0.30].
      Lower values correspond to shorter average isolation path lengths (more anomalous).
    - offset_: scikit-learn decision boundary set at the `contamination` quantile of
      training `score_samples`.
    - anomaly_score: `offset_ - raw_score_samples` (equivalent to `-decision_function(X)`).
      Values > 0.0 are flagged as anomalous (`anomaly_flag = 1`); higher values indicate
      stronger deviation from the normal baseline.
    """

    MODEL_VERSION = "iforest-aiclusterkpi-v1.0.0"

    def __init__(
        self,
        n_estimators: int = 200,
        max_samples: int = 256,
        contamination: float = 0.02,
        random_state: int = 42,
        max_gap_seconds: float = 180.0,
    ):
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state

        self.feature_builder = AnomalyFeatureBuilder(max_gap_seconds=max_gap_seconds)
        self.scaler = RobustScaler()
        self.model = IsolationForest(
            n_estimators=self.n_estimators,
            max_samples=self.max_samples,
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=1,  # Memory-safe on 8 GB RAM Windows systems
        )
        self.is_fitted: bool = False
        self.severity_thresholds_raw: Dict[str, float] = {}
        self.training_rows: int = 0
        self.training_datasets: List[str] = []
        self.created_at: Optional[str] = None

    def fit(
        self,
        df_train: pd.DataFrame,
        training_datasets: Optional[List[str]] = None,
    ) -> "IsolationForestDetector":
        """
        Fits scaler and Isolation Forest on baseline training telemetry.
        Computes training score quantiles to calibrate anomaly severity rules.
        """
        featured = self.feature_builder.transform(
            df_train, dropna_warmup=True, preserve_input_order=False
        )
        X = featured[self.feature_builder.FEATURE_COLS].to_numpy(dtype=np.float32)

        X_scaled = self.scaler.fit_transform(X)
        self.model.fit(X_scaled)

        # Compute baseline score quantiles on training data (raw score_samples: lower = more anomalous)
        train_raw_scores = self.model.score_samples(X_scaled)
        self.severity_thresholds_raw = {
            "threshold_anomaly": float(self.model.offset_),
            "q01_medium": float(np.quantile(train_raw_scores, 0.01)),
            "q005_high": float(np.quantile(train_raw_scores, 0.005)),
            "q001_critical": float(np.quantile(train_raw_scores, 0.001)),
        }

        self.is_fitted = True
        self.training_rows = int(len(featured))
        self.training_datasets = training_datasets or ["AIClusterKPI/train1", "AIClusterKPI/train2"]
        self.created_at = datetime.now(timezone.utc).isoformat()
        return self

    def _assign_severity(self, raw_score: float, flag: int) -> str:
        """
        Maps raw Isolation Forest score_samples to severity based on training baseline quantiles:
        - normal: anomaly_flag == 0 (within normal training baseline envelope)
        - low: flagged, within top 2% to 1% tail of training baseline
        - medium: flagged, within top 1% to 0.5% tail of training baseline
        - high: flagged, within top 0.5% to 0.1% tail of training baseline
        - critical: flagged, more extreme than 99.9% of all training baseline points
        """
        if flag == 0:
            return "normal"
        if raw_score < self.severity_thresholds_raw["q001_critical"]:
            return "critical"
        if raw_score < self.severity_thresholds_raw["q005_high"]:
            return "high"
        if raw_score < self.severity_thresholds_raw["q01_medium"]:
            return "medium"
        return "low"

    def predict_df(self, df: pd.DataFrame, preserve_input_order: bool = True) -> pd.DataFrame:
        """
        Runs inference on telemetry DataFrame and returns standardized columns:
        [timestamp, node_id, anomaly_flag, anomaly_score, raw_score_samples,
         severity, cpu_utilization_pct, mem_available_gb, disk_io_wait, net_in_mbps, model_version]
        """
        if not self.is_fitted:
            raise RuntimeError("IsolationForestDetector must be fitted or loaded before prediction.")

        featured = self.feature_builder.transform(
            df, dropna_warmup=False, preserve_input_order=preserve_input_order
        )
        X = featured[self.feature_builder.FEATURE_COLS].to_numpy(dtype=np.float32)
        X_scaled = self.scaler.transform(X)

        raw_scores = self.model.score_samples(X_scaled)
        # Positive anomaly_score (> 0.0) means anomalous; higher = stronger anomaly
        anomaly_scores = self.model.offset_ - raw_scores
        flags = (raw_scores < self.model.offset_).astype(np.int32)
        severities = [self._assign_severity(float(s), int(f)) for s, f in zip(raw_scores, flags)]

        result = pd.DataFrame({
            "timestamp": featured["timestamp"],
            "node_id": featured["node_id"].astype(str),
            "anomaly_flag": flags,
            "anomaly_score": anomaly_scores.astype(np.float32),
            "raw_score_samples": raw_scores.astype(np.float32),
            "severity": severities,
            "cpu_utilization_pct": featured["cpu_utilization_pct"].astype(np.float32),
            "mem_available_gb": featured["mem_available_gb"].astype(np.float32),
            "disk_io_wait": featured["disk_io_wait"].astype(np.float32),
            "net_in_mbps": featured["net_in_mbps"].astype(np.float32),
            "model_version": self.MODEL_VERSION,
        })
        return result

    def predict_records(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Returns structured list of AnomalyPrediction dictionaries."""
        pred_df = self.predict_df(df, preserve_input_order=True)
        records = []
        for row in pred_df.itertuples(index=False):
            pred = AnomalyPrediction(
                timestamp=pd.Timestamp(row.timestamp).to_pydatetime(),
                node_id=str(row.node_id),
                anomaly_flag=int(row.anomaly_flag),
                anomaly_score=round(float(row.anomaly_score), 6),
                raw_score_samples=round(float(row.raw_score_samples), 6),
                severity=row.severity,
                supporting_kpis=SupportingKPIs(
                    cpu_utilization_pct=round(float(row.cpu_utilization_pct), 4),
                    mem_available_gb=round(float(row.mem_available_gb), 4),
                    disk_io_wait=round(float(row.disk_io_wait), 4),
                    net_in_mbps=round(float(row.net_in_mbps), 4),
                ),
                model_version=str(row.model_version),
            )
            records.append(pred.model_dump())
        return records

    def get_metadata(self) -> AnomalyModelMetadata:
        """Builds structured metadata summary for persistence."""
        return AnomalyModelMetadata(
            model_version=self.MODEL_VERSION,
            model_type="IsolationForest",
            created_at=self.created_at or datetime.now(timezone.utc).isoformat(),
            training_datasets=self.training_datasets,
            training_rows=self.training_rows,
            features=list(self.feature_builder.FEATURE_COLS),
            hyperparameters={
                "n_estimators": self.n_estimators,
                "max_samples": self.max_samples,
                "contamination": self.contamination,
                "random_state": self.random_state,
                "scaler": "RobustScaler",
                "baseline_window_min": self.feature_builder.baseline_window,
                "short_window_min": self.feature_builder.short_window,
                "max_gap_seconds": self.feature_builder.max_gap_seconds,
            },
            severity_thresholds_raw_score=self.severity_thresholds_raw,
            score_interpretation=(
                "anomaly_score = offset_ - score_samples(X) = -decision_function(X). "
                "anomaly_score > 0.0 triggers anomaly_flag=1. Severity tiers map raw "
                "score_samples against training baseline quantiles (2%, 1%, 0.5%, 0.1%)."
            ),
        )

    def save(self, artifact_dir: str = r"ml\artifacts\anomaly") -> Dict[str, str]:
        """Persists trained detector pipeline via Joblib and writes metadata JSON."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted detector.")
        os.makedirs(artifact_dir, exist_ok=True)
        model_path = os.path.join(artifact_dir, "isolation_forest_pipeline.joblib")
        meta_path = os.path.join(artifact_dir, "model_metadata.json")

        joblib.dump(self, model_path, compress=3)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(self.get_metadata().model_dump(), f, indent=2)

        return {"model_path": model_path, "metadata_path": meta_path}

    @classmethod
    def load(cls, artifact_path: str = r"ml\artifacts\anomaly\isolation_forest_pipeline.joblib") -> "IsolationForestDetector":
        """Loads a saved IsolationForestDetector artifact via Joblib."""
        if not os.path.exists(artifact_path):
            raise FileNotFoundError(f"Model artifact not found: {artifact_path}")
        detector = joblib.load(artifact_path)
        if not isinstance(detector, cls):
            raise TypeError(f"Loaded artifact is not an IsolationForestDetector: {type(detector)}")
        return detector

