"""Reusable Unsupervised Workload Clustering Inference Engine (Phase 4).

Loads the persisted K-Means model, StandardScaler, and clustering metadata,
applies identical causal feature construction and scaling (never refitting or
training during inference), and returns nearest-centroid cluster assignments
with distance-based out-of-distribution warnings instead of fake probabilities.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import pandas as pd

from ml.models.workload_classification.kmeans_clusterer import (
    WorkloadFeatureBuilder,
    WorkloadKMeansClusterer,
)
from ml.schemas.workload_classification import WorkloadClusterPrediction


DEFAULT_KMEANS_PATH = r"ml\artifacts\workload_classification\kmeans_model.joblib"
DEFAULT_SCALER_PATH = r"ml\artifacts\workload_classification\scaler.joblib"
DEFAULT_METADATA_PATH = r"ml\artifacts\workload_classification\clustering_metadata.json"


class WorkloadClusterPredictor:
    """High-level inference interface for unsupervised K-Means workload clustering."""

    def __init__(
        self,
        kmeans_path: str = DEFAULT_KMEANS_PATH,
        scaler_path: str = DEFAULT_SCALER_PATH,
        metadata_path: str = DEFAULT_METADATA_PATH,
    ):
        self.kmeans_path = kmeans_path
        self.scaler_path = scaler_path
        self.metadata_path = metadata_path

        self._clusterer: Optional[WorkloadKMeansClusterer] = None
        self._metadata: Optional[Dict[str, Any]] = None
        self._feature_builder = WorkloadFeatureBuilder()

    @property
    def metadata(self) -> Optional[Dict[str, Any]]:
        if self._metadata is None and os.path.exists(self.metadata_path):
            with open(self.metadata_path, "r", encoding="utf-8") as f:
                self._metadata = json.load(f)
        return self._metadata

    @property
    def clusterer(self) -> WorkloadKMeansClusterer:
        if self._clusterer is None:
            meta = self.metadata or {}
            threshold_p99 = meta.get("validation_p99_centroid_distance")
            descriptions: Dict[int, str] = {}
            for cid_str, prof in meta.get("cluster_profiles", {}).items():
                if "descriptive_label" in prof:
                    descriptions[int(cid_str)] = str(prof["descriptive_label"])

            self._clusterer = WorkloadKMeansClusterer.load_from_artifacts(
                kmeans_path=self.kmeans_path,
                scaler_path=self.scaler_path,
                distance_threshold_p99=threshold_p99,
                cluster_descriptions=descriptions,
            )
        return self._clusterer

    def _build_prediction_records(self, feat_df: pd.DataFrame) -> List[Dict[str, Any]]:
        cluster_ids, distances = self.clusterer.predict(feat_df)
        p99_thresh = self.clusterer.distance_threshold_p99

        records: List[Dict[str, Any]] = []
        for idx, (cid, dist) in enumerate(zip(cluster_ids, distances)):
            cid_int = int(cid)
            dist_val = round(float(dist), 6)
            desc = self.clusterer.cluster_descriptions.get(
                cid_int, f"Cluster {cid_int} (no label metadata)"
            )

            is_outlier = False
            warning_msg = None
            if p99_thresh is not None and dist_val > float(p99_thresh):
                is_outlier = True
                warning_msg = (
                    f"Distance {dist_val:.3f} exceeds validation 99th-percentile threshold "
                    f"({float(p99_thresh):.3f}); observation may lie outside typical training regimes."
                )

            pred = WorkloadClusterPrediction(
                timestamp=pd.Timestamp(feat_df["timestamp"].iloc[idx]).to_pydatetime(),
                assignment_type="unsupervised_kmeans_cluster",
                cluster_id=cid_int,
                descriptive_label=desc,
                centroid_distance=dist_val,
                distance_threshold_p99=round(float(p99_thresh), 6) if p99_thresh is not None else None,
                is_distant_outlier=is_outlier,
                warning=warning_msg,
                measured_cpu_utilization_pct=round(float(feat_df["cpu_utilization_pct"].iloc[idx]), 4),
                measured_mem_used_gib=round(float(feat_df["mem_used_gib"].iloc[idx]), 4),
                model_version=self.clusterer.MODEL_VERSION,
            )
            records.append(pred.model_dump())
        return records

    def predict_from_history(self, history_df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Compute causal features from a single continuous telemetry run and assign clusters."""
        feat_df, meta = self._feature_builder.transform_single_run(history_df)
        if feat_df.empty:
            raise ValueError(
                "Insufficient historical span for causal features (at least 300s of prior samples required)."
            )
        if meta.get("has_stale_tail"):
            raise ValueError(
                f"Latest input telemetry at {meta['latest_input_timestamp']} is unusable due to a trailing temporal gap "
                f"or insufficient continuous post-gap history; latest usable observation was {meta['latest_usable_timestamp']}."
            )
        return self._build_prediction_records(feat_df)

    def predict_latest(self, history_df: pd.DataFrame) -> Dict[str, Any]:
        """Assign nearest cluster for the latest observation in a recent history window."""
        return self.predict_from_history(history_df)[-1]

