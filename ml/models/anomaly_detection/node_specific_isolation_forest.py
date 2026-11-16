"""Node-Specific Isolation Forest Ensemble for GreenOps Phase 2.1.

Reuses Phase 2 IsolationForestDetector, AnomalyFeatureBuilder, and anomaly
schemas without modifying existing Phase 2 code or artifacts. Trains one
independent RobustScaler + IsolationForest per cluster node_id and optionally
supports fallback to the preserved global IsolationForestDetector for unseen nodes.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from ml.features.anomaly_features import AnomalyFeatureBuilder
from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector
from ml.schemas.anomaly import AnomalyPrediction, SupportingKPIs


class NodeSpecificIsolationForestDetector:
    """Wrapper managing one Phase 2 IsolationForestDetector per cluster node."""

    MODEL_VERSION = "iforest-aiclusterkpi-node-specific-v2.1.0"

    def __init__(
        self,
        n_estimators: int = 200,
        max_samples: int = 256,
        contamination: float = 0.02,
        random_state: int = 42,
        max_gap_seconds: float = 180.0,
        fallback_artifact_path: Optional[str] = None,
    ):
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state
        self.max_gap_seconds = max_gap_seconds
        self.fallback_artifact_path = fallback_artifact_path

        self.node_detectors: Dict[str, IsolationForestDetector] = {}
        self.training_datasets: List[str] = []
        self.created_at: Optional[str] = None
        self.is_fitted: bool = False
        self._input_validator = AnomalyFeatureBuilder(max_gap_seconds=max_gap_seconds)
        self._fallback_detector: Optional[IsolationForestDetector] = None

    def _get_fallback_detector(self) -> Optional[IsolationForestDetector]:
        if self._fallback_detector is None and self.fallback_artifact_path:
            if os.path.exists(self.fallback_artifact_path):
                self._fallback_detector = IsolationForestDetector.load(self.fallback_artifact_path)
        return self._fallback_detector

    def fit(
        self,
        df_train: pd.DataFrame,
        training_datasets: Optional[List[str]] = None,
    ) -> "NodeSpecificIsolationForestDetector":
        """Fit an independent IsolationForestDetector for each node_id."""
        validated = self._input_validator.validate_input(df_train)
        self.node_detectors = {}

        for node_id, node_df in validated.groupby("node_id", sort=True):
            detector = IsolationForestDetector(
                n_estimators=self.n_estimators,
                max_samples=self.max_samples,
                contamination=self.contamination,
                random_state=self.random_state,
                max_gap_seconds=self.max_gap_seconds,
            )
            detector.fit(node_df, training_datasets=training_datasets)
            self.node_detectors[str(node_id)] = detector

        self.is_fitted = True
        self.training_datasets = training_datasets or ["AIClusterKPI/train1", "AIClusterKPI/train2"]
        self.created_at = datetime.now(timezone.utc).isoformat()
        return self

    def predict_df(self, df: pd.DataFrame, preserve_input_order: bool = True) -> pd.DataFrame:
        """Run per-node inference using each node's dedicated detector."""
        if not self.is_fitted:
            raise RuntimeError("NodeSpecificIsolationForestDetector must be fitted or loaded first.")

        validated = self._input_validator.validate_input(df)
        validated["_orig_pos"] = np.arange(len(validated))

        pred_chunks: List[pd.DataFrame] = []
        fallback = self._get_fallback_detector()

        for node_id, node_df in validated.groupby("node_id", sort=False):
            node_key = str(node_id)
            orig_pos = node_df["_orig_pos"].to_numpy()
            clean_node_df = node_df.drop(columns=["_orig_pos"])

            if node_key in self.node_detectors:
                pred = self.node_detectors[node_key].predict_df(
                    clean_node_df, preserve_input_order=True
                )
                pred["model_version"] = self.MODEL_VERSION
            elif fallback is not None:
                pred = fallback.predict_df(clean_node_df, preserve_input_order=True)
                pred["model_version"] = f"{fallback.MODEL_VERSION}-fallback"
            else:
                raise ValueError(
                    f"Unknown node_id '{node_key}' and no fallback global detector available."
                )

            pred["_orig_pos"] = orig_pos
            pred_chunks.append(pred)

        combined = pd.concat(pred_chunks, ignore_index=True)
        if preserve_input_order:
            combined = combined.sort_values("_orig_pos").reset_index(drop=True)
        else:
            combined = combined.sort_values(["node_id", "timestamp"]).reset_index(drop=True)

        return combined.drop(columns=["_orig_pos"])

    def predict_records(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Return standardized AnomalyPrediction dictionaries."""
        pred_df = self.predict_df(df, preserve_input_order=True)
        records: List[Dict[str, Any]] = []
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

    def get_metadata(self) -> Dict[str, Any]:
        """Return structured metadata covering each node-specific detector."""
        return {
            "model_version": self.MODEL_VERSION,
            "model_type": "NodeSpecificIsolationForest",
            "created_at": self.created_at or datetime.now(timezone.utc).isoformat(),
            "training_datasets": self.training_datasets,
            "nodes": sorted(self.node_detectors.keys()),
            "total_training_rows": int(
                sum(det.training_rows for det in self.node_detectors.values())
            ),
            "per_node_training_rows": {
                k: int(det.training_rows) for k, det in sorted(self.node_detectors.items())
            },
            "per_node_severity_thresholds_raw": {
                k: det.severity_thresholds_raw
                for k, det in sorted(self.node_detectors.items())
            },
            "features": list(AnomalyFeatureBuilder.FEATURE_COLS),
            "hyperparameters": {
                "n_estimators": self.n_estimators,
                "max_samples": self.max_samples,
                "contamination": self.contamination,
                "random_state": self.random_state,
                "scaler": "RobustScaler (per-node)",
                "baseline_window_min": self._input_validator.baseline_window,
                "short_window_min": self._input_validator.short_window,
                "max_gap_seconds": self.max_gap_seconds,
            },
            "fallback_artifact_path": self.fallback_artifact_path,
        }

    def save(
        self, artifact_dir: str = r"ml\artifacts\anomaly\node_specific"
    ) -> Dict[str, str]:
        """Persist node-specific ensemble and metadata under separate subdirectory."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted NodeSpecificIsolationForestDetector.")
        os.makedirs(artifact_dir, exist_ok=True)
        model_path = os.path.join(artifact_dir, "node_specific_isolation_forest.joblib")
        meta_path = os.path.join(artifact_dir, "node_specific_metadata.json")

        # Clear transient fallback instance before pickling
        self._fallback_detector = None
        joblib.dump(self, model_path, compress=3)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(self.get_metadata(), f, indent=2)

        return {"model_path": model_path, "metadata_path": meta_path}

    @classmethod
    def load(
        cls,
        artifact_path: str = r"ml\artifacts\anomaly\node_specific\node_specific_isolation_forest.joblib",
    ) -> "NodeSpecificIsolationForestDetector":
        """Load persisted NodeSpecificIsolationForestDetector artifact."""
        if not os.path.exists(artifact_path):
            raise FileNotFoundError(f"Node-specific artifact not found: {artifact_path}")
        detector = joblib.load(artifact_path)
        if not isinstance(detector, cls):
            raise TypeError(
                f"Loaded artifact is not a NodeSpecificIsolationForestDetector: {type(detector)}"
            )
        if detector.fallback_artifact_path and not os.path.exists(detector.fallback_artifact_path):
            sibling_fallback = Path(artifact_path).resolve().parent.parent / "isolation_forest_pipeline.joblib"
            default_rel_fallback = Path(r"ml\artifacts\anomaly\isolation_forest_pipeline.joblib")
            if sibling_fallback.exists():
                detector.fallback_artifact_path = str(sibling_fallback)
            elif default_rel_fallback.exists():
                detector.fallback_artifact_path = str(default_rel_fallback)
        return detector

