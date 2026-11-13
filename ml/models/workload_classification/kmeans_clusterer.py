"""Workload Clustering Feature Builder & K-Means Model (Phase 4).

Reuses Phase 3 ForecastingFeatureBuilder (which wraps Phase 1
TimeSeriesFeatureGenerator and BaseDatasetAdapter.calculate_sampling_interval)
to derive compact, strictly causal CPU/RAM workload features without using
identifiers (timestamps, run IDs, worker IDs, experiment IDs) as numeric
clustering inputs.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from ml.data.adapters.base_adapter import BaseDatasetAdapter
from ml.features.time_series_features import TimeSeriesFeatureGenerator
from ml.models.forecasting.random_forest_forecaster import ForecastingFeatureBuilder


class WorkloadFeatureBuilder:
    """Builds 9 strictly causal CPU/RAM workload features for K-Means clustering."""

    WINDOW_SECONDS: float = 300.0

    FEATURE_NAMES: List[str] = [
        "cpu_utilization_pct",
        "mem_used_gib",
        "cpu_to_ram_ratio",
        "cpu_utilization_pct_roll_mean_300s",
        "cpu_utilization_pct_roll_std_300s",
        "mem_used_gib_roll_mean_300s",
        "mem_used_gib_roll_std_300s",
        "cpu_trend_300s",
        "mem_trend_300s",
    ]

    REMOVED_FEATURES_RATIONALE: List[str] = [
        "Timestamps, run_id, worker_id, experiment, cni removed from clustering vectors to prevent distance distortion by identifiers.",
        "Cyclical time encodings (hour_sin, hour_cos, day_sin, day_cos) removed so clusters reflect workload resource behavior rather than experiment wall-clock dates.",
        "Redundant intermediate lags (30s, 60s, 180s) and overlapping 60s/600s rolling stats removed to avoid multi-collinear Euclidean weighting in K-Means.",
    ]

    def __init__(self) -> None:
        self._validator = ForecastingFeatureBuilder

    def transform_single_run(self, run_df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """Compute 9 causal 300s workload features within a single isolated run."""
        df = self._validator.validate_timeseries_input(run_df)
        df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="first")
        df = df.reset_index(drop=True)
        latest_input_ts = pd.Timestamp(df["timestamp"].iloc[-1])

        interval_sec = BaseDatasetAdapter.calculate_sampling_interval(df, time_col="timestamp")
        if interval_sec <= 0.0:
            raise ValueError("Unable to determine positive sampling interval from timestamps.")

        win_steps = max(1, int(round(self.WINDOW_SECONDS / interval_sec)))
        gen = TimeSeriesFeatureGenerator(
            lags=[win_steps],
            rolling_windows=[win_steps],
            time_features=False,
            max_gap_multiplier=3.0,
        )
        raw_df = gen.transform(
            df,
            target_cols=["cpu_utilization_pct", "mem_used_gib"],
            group_cols=None,
            time_col="timestamp",
            sampling_interval_sec=interval_sec,
        )

        feat_df = raw_df[["timestamp", "cpu_utilization_pct", "mem_used_gib"]].copy()
        feat_df["cpu_utilization_pct_roll_mean_300s"] = raw_df[f"cpu_utilization_pct_roll_mean_{win_steps}"]
        feat_df["cpu_utilization_pct_roll_std_300s"] = raw_df[f"cpu_utilization_pct_roll_std_{win_steps}"]
        feat_df["mem_used_gib_roll_mean_300s"] = raw_df[f"mem_used_gib_roll_mean_{win_steps}"]
        feat_df["mem_used_gib_roll_std_300s"] = raw_df[f"mem_used_gib_roll_std_{win_steps}"]

        cpu_lag_300 = raw_df[f"cpu_utilization_pct_lag_{win_steps}"]
        mem_lag_300 = raw_df[f"mem_used_gib_lag_{win_steps}"]

        # Guard RAM denominator against zero (CODEF paired minimum is ~0.50 GiB)
        denom = np.maximum(feat_df["mem_used_gib"].to_numpy(dtype=np.float32), 0.05)
        feat_df["cpu_to_ram_ratio"] = (
            feat_df["cpu_utilization_pct"].to_numpy(dtype=np.float32) / denom
        ).astype(np.float32)
        feat_df["cpu_trend_300s"] = (feat_df["cpu_utilization_pct"] - cpu_lag_300).astype(np.float32)
        feat_df["mem_trend_300s"] = (feat_df["mem_used_gib"] - mem_lag_300).astype(np.float32)

        feat_df = feat_df.dropna(subset=self.FEATURE_NAMES).reset_index(drop=True)
        for col in self.FEATURE_NAMES:
            feat_df[col] = feat_df[col].astype(np.float32)

        latest_usable_ts = pd.Timestamp(feat_df["timestamp"].iloc[-1]) if not feat_df.empty else None
        has_stale_tail = bool(latest_usable_ts is None or latest_usable_ts < latest_input_ts)

        meta: Dict[str, Any] = {
            "sampling_interval_sec": float(interval_sec),
            "usable_rows": int(len(feat_df)),
            "latest_input_timestamp": latest_input_ts.isoformat(),
            "latest_usable_timestamp": latest_usable_ts.isoformat() if latest_usable_ts is not None else None,
            "has_stale_tail": has_stale_tail,
        }
        return feat_df, meta


class WorkloadKMeansClusterer:
    """Lightweight StandardScaler + KMeans workload clustering wrapper."""

    MODEL_VERSION = "kmeans-codef-v1.0.0"

    def __init__(
        self,
        n_clusters: int = 4,
        n_init: int = 10,
        max_iter: int = 300,
        random_state: int = 42,
    ):
        self.n_clusters = int(n_clusters)
        self.n_init = int(n_init)
        self.max_iter = int(max_iter)
        self.random_state = int(random_state)

        self.feature_names: List[str] = list(WorkloadFeatureBuilder.FEATURE_NAMES)
        self.scaler = StandardScaler()
        self.model = KMeans(
            n_clusters=self.n_clusters,
            n_init=self.n_init,
            max_iter=self.max_iter,
            random_state=self.random_state,
        )
        self.is_fitted: bool = False
        self.training_rows: int = 0
        self.created_at: Optional[str] = None
        self.distance_threshold_p99: Optional[float] = None
        self.cluster_descriptions: Dict[int, str] = {}

    def _extract_feature_matrix(self, X: pd.DataFrame) -> np.ndarray:
        if not isinstance(X, pd.DataFrame) or X.empty:
            raise ValueError("Input feature DataFrame must be non-empty.")
        missing = [c for c in self.feature_names if c not in X.columns]
        if missing:
            raise ValueError(f"Missing required clustering features: {missing}")

        mat = X[self.feature_names].to_numpy(dtype=np.float32)
        if not np.isfinite(mat).all():
            raise ValueError("Clustering features contain NaN or infinite values.")
        return mat

    def fit(self, X_train: pd.DataFrame) -> "WorkloadKMeansClusterer":
        """Fit StandardScaler and KMeans strictly on training data."""
        X_mat = self._extract_feature_matrix(X_train)
        X_scaled = self.scaler.fit_transform(X_mat)
        self.model.fit(X_scaled)
        self.is_fitted = True
        self.training_rows = int(len(X_mat))
        self.created_at = datetime.now(timezone.utc).isoformat()
        return self

    def transform_scaled(self, X: pd.DataFrame) -> np.ndarray:
        """Apply fitted training scaler without refitting."""
        if not self.is_fitted:
            raise RuntimeError("Clusterer must be fitted or loaded before transforming.")
        X_mat = self._extract_feature_matrix(X)
        return self.scaler.transform(X_mat)

    def predict(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """Return (cluster_ids, euclidean_distances_to_assigned_centroid)."""
        X_scaled = self.transform_scaled(X)
        all_dists = self.model.transform(X_scaled)
        cluster_ids = np.argmin(all_dists, axis=1).astype(np.int32)
        assigned_dists = all_dists[np.arange(len(cluster_ids)), cluster_ids].astype(np.float32)
        return cluster_ids, assigned_dists

    def get_centroids_tables(self) -> Tuple[Dict[str, Dict[str, float]], Dict[str, Dict[str, float]]]:
        """Return cluster centroids in both scaled space and original physical units."""
        if not self.is_fitted:
            raise RuntimeError("Clusterer must be fitted before inspecting centroids.")
        scaled_centers = self.model.cluster_centers_
        orig_centers = self.scaler.inverse_transform(scaled_centers)

        scaled_dict: Dict[str, Dict[str, float]] = {}
        orig_dict: Dict[str, Dict[str, float]] = {}
        for cid in range(self.n_clusters):
            key = str(cid)
            scaled_dict[key] = {
                name: round(float(val), 6)
                for name, val in zip(self.feature_names, scaled_centers[cid])
            }
            orig_dict[key] = {
                name: round(float(val), 6)
                for name, val in zip(self.feature_names, orig_centers[cid])
            }
        return scaled_dict, orig_dict

    def save(
        self,
        artifact_dir: str = r"ml\artifacts\workload_classification",
    ) -> Dict[str, str]:
        """Persist fitted KMeans model and StandardScaler separately via Joblib."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted WorkloadKMeansClusterer.")
        os.makedirs(artifact_dir, exist_ok=True)
        model_path = os.path.join(artifact_dir, "kmeans_model.joblib")
        scaler_path = os.path.join(artifact_dir, "scaler.joblib")

        joblib.dump(self.model, model_path, compress=3)
        joblib.dump(self.scaler, scaler_path, compress=3)
        return {"kmeans_model": model_path, "scaler": scaler_path}

    @classmethod
    def load_from_artifacts(
        cls,
        kmeans_path: str = r"ml\artifacts\workload_classification\kmeans_model.joblib",
        scaler_path: str = r"ml\artifacts\workload_classification\scaler.joblib",
        distance_threshold_p99: Optional[float] = None,
        cluster_descriptions: Optional[Dict[int, str]] = None,
    ) -> "WorkloadKMeansClusterer":
        """Reconstruct fitted WorkloadKMeansClusterer from saved Joblib artifacts."""
        if not os.path.exists(kmeans_path):
            raise FileNotFoundError(f"KMeans artifact not found: {kmeans_path}")
        if not os.path.exists(scaler_path):
            raise FileNotFoundError(f"Scaler artifact not found: {scaler_path}")

        kmeans_obj = joblib.load(kmeans_path)
        scaler_obj = joblib.load(scaler_path)
        if not isinstance(kmeans_obj, KMeans):
            raise TypeError(f"Expected KMeans object, got {type(kmeans_obj)}")
        if not isinstance(scaler_obj, StandardScaler):
            raise TypeError(f"Expected StandardScaler object, got {type(scaler_obj)}")

        instance = cls(
            n_clusters=int(kmeans_obj.n_clusters),
            n_init=int(kmeans_obj.n_init) if isinstance(kmeans_obj.n_init, int) else 10,
            max_iter=int(kmeans_obj.max_iter),
            random_state=int(kmeans_obj.random_state) if kmeans_obj.random_state is not None else 42,
        )
        instance.model = kmeans_obj
        instance.scaler = scaler_obj
        instance.is_fitted = True
        instance.distance_threshold_p99 = distance_threshold_p99
        instance.cluster_descriptions = cluster_descriptions or {}
        return instance

