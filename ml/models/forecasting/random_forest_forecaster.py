"""Random Forest CPU & RAM Forecasting Models and Leakage-Free Feature Builder.

Reuses Phase 1 BaseDatasetAdapter.calculate_sampling_interval and
TimeSeriesFeatureGenerator without duplicating core lag/rolling/time logic.
Ensures consistent physical time durations across 5s and 30s CODEF sampling rates
and strictly prevents cross-run or future data leakage.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from ml.data.adapters.base_adapter import BaseDatasetAdapter
from ml.features.time_series_features import TimeSeriesFeatureGenerator


HORIZON_SECONDS: float = 900.0  # 15 minutes
MIN_HISTORY_SECONDS: float = 600.0  # 10-minute trailing rolling warmup

# Physical lookback durations (seconds) mapped cleanly per sampling interval
LAG_DURATIONS_SEC: Tuple[int, ...] = (30, 60, 180, 300)
ROLL_DURATIONS_SEC: Tuple[int, ...] = (60, 300, 600)
TARGET_COLS: Tuple[str, str] = ("cpu_utilization_pct", "mem_used_gib")
TIME_FEATURE_COLS: Tuple[str, ...] = ("hour_sin", "hour_cos", "day_sin", "day_cos")


def _build_canonical_feature_names() -> List[str]:
    """Deterministic feature list matching ForecastingFeatureBuilder output."""
    names: List[str] = list(TARGET_COLS)
    for col in TARGET_COLS:
        for lag_s in LAG_DURATIONS_SEC:
            names.append(f"{col}_lag_{lag_s}s")
        for win_s in ROLL_DURATIONS_SEC:
            names.extend(
                [
                    f"{col}_roll_mean_{win_s}s",
                    f"{col}_roll_std_{win_s}s",
                    f"{col}_roll_min_{win_s}s",
                    f"{col}_roll_max_{win_s}s",
                ]
            )
    names.extend(TIME_FEATURE_COLS)
    return names


class ForecastingFeatureBuilder:
    """Builds interval-normalized causal features and 15-minute-ahead targets."""

    FEATURE_NAMES: List[str] = _build_canonical_feature_names()
    REQUIRED_COLS: List[str] = ["timestamp", "cpu_utilization_pct", "mem_used_gib"]

    @staticmethod
    def validate_timeseries_input(df: pd.DataFrame) -> pd.DataFrame:
        """Validate required telemetry schema, timestamps, and physical non-negativity."""
        if not isinstance(df, pd.DataFrame):
            raise ValueError("Input must be a pandas DataFrame.")
        if df.empty:
            raise ValueError("Input DataFrame is empty.")

        missing = [c for c in ForecastingFeatureBuilder.REQUIRED_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing required forecasting columns: {missing}")

        clean = df.copy()
        try:
            clean["timestamp"] = pd.to_datetime(clean["timestamp"], errors="raise")
        except Exception as exc:
            raise ValueError(f"Invalid timestamp values in input: {exc}") from exc

        if clean["timestamp"].isna().any():
            raise ValueError("Input contains null/NaT timestamps.")

        for col in TARGET_COLS:
            try:
                clean[col] = pd.to_numeric(clean[col], errors="raise").astype(np.float32)
            except Exception as exc:
                raise ValueError(f"Column '{col}' contains non-numeric values: {exc}") from exc
            if not np.isfinite(clean[col]).all():
                raise ValueError(f"Column '{col}' contains NaN or infinite values.")
            if (clean[col] < 0.0).any():
                raise ValueError(f"Column '{col}' contains physically invalid negative values (< 0).")

        return clean

    @staticmethod
    def compute_horizon_steps(interval_sec: float, horizon_sec: float = HORIZON_SECONDS) -> int:
        """Compute exact integer sample steps for the target horizon from observed interval."""
        if interval_sec <= 0.0 or not np.isfinite(interval_sec):
            raise ValueError(f"Invalid sampling interval: {interval_sec}")
        ratio = horizon_sec / float(interval_sec)
        steps = int(round(ratio))
        if steps < 1 or abs(steps * interval_sec - horizon_sec) > interval_sec * 0.5:
            raise ValueError(
                f"Sampling interval {interval_sec}s cannot cleanly represent {horizon_sec}s horizon."
            )
        return steps

    def transform_single_run(
        self,
        run_df: pd.DataFrame,
        include_targets: bool = True,
        validate_horizon: bool = True,
    ) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """Generate strictly causal features (and optional 15m future targets) for one run.

        Enforces uniform physical lookback windows across different sampling rates
        using Phase 1's TimeSeriesFeatureGenerator and checks actual timestamp
        differences for both gap isolation and target alignment.
        """
        df = self.validate_timeseries_input(run_df)
        df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="first")
        df = df.reset_index(drop=True)
        latest_input_ts = pd.Timestamp(df["timestamp"].iloc[-1])

        interval_sec = BaseDatasetAdapter.calculate_sampling_interval(df, time_col="timestamp")
        if interval_sec <= 0.0:
            raise ValueError("Unable to determine positive sampling interval from timestamps.")

        horizon_steps: Optional[int] = (
            self.compute_horizon_steps(interval_sec) if (validate_horizon or include_targets) else None
        )

        # Convert physical lookbacks (in seconds) to unique step counts for this run's interval
        lag_steps = [max(1, int(round(sec / interval_sec))) for sec in LAG_DURATIONS_SEC]
        roll_steps = [max(1, int(round(sec / interval_sec))) for sec in ROLL_DURATIONS_SEC]

        gen = TimeSeriesFeatureGenerator(
            lags=sorted(set(lag_steps)),
            rolling_windows=sorted(set(roll_steps)),
            time_features=True,
            max_gap_multiplier=3.0,
        )
        raw_feat_df = gen.transform(
            df,
            target_cols=list(TARGET_COLS),
            group_cols=None,
            time_col="timestamp",
            sampling_interval_sec=interval_sec,
        )

        # Assign physical-duration canonical columns explicitly (handles non-unique step counts safely)
        feat_df = raw_feat_df[["timestamp", *TARGET_COLS, *TIME_FEATURE_COLS]].copy()
        for col in TARGET_COLS:
            for lag_sec, k_steps in zip(LAG_DURATIONS_SEC, lag_steps):
                feat_df[f"{col}_lag_{lag_sec}s"] = raw_feat_df[f"{col}_lag_{k_steps}"]
            for win_sec, w_steps in zip(ROLL_DURATIONS_SEC, roll_steps):
                feat_df[f"{col}_roll_mean_{win_sec}s"] = raw_feat_df[f"{col}_roll_mean_{w_steps}"]
                feat_df[f"{col}_roll_std_{win_sec}s"] = raw_feat_df[f"{col}_roll_std_{w_steps}"]
                feat_df[f"{col}_roll_min_{win_sec}s"] = raw_feat_df[f"{col}_roll_min_{w_steps}"]
                feat_df[f"{col}_roll_max_{win_sec}s"] = raw_feat_df[f"{col}_roll_max_{w_steps}"]
        feat_df["sampling_interval_sec"] = np.float32(interval_sec)

        if include_targets:
            assert horizon_steps is not None
            future_ts = feat_df["timestamp"].shift(-horizon_steps)
            actual_horizon_sec = (future_ts - feat_df["timestamp"]).dt.total_seconds()
            # Ensure target timestamp truly falls 15 min (+/- 1 sampling step) ahead
            valid_horizon = (
                actual_horizon_sec.notna()
                & (actual_horizon_sec >= HORIZON_SECONDS - interval_sec)
                & (actual_horizon_sec <= HORIZON_SECONDS + interval_sec)
            )
            feat_df["target_timestamp"] = future_ts
            feat_df["target_cpu_15m"] = feat_df["cpu_utilization_pct"].shift(-horizon_steps).astype(np.float32)
            feat_df["target_ram_15m"] = feat_df["mem_used_gib"].shift(-horizon_steps).astype(np.float32)
            feat_df = feat_df[valid_horizon].copy()

        # Drop warmup rows where causal max lag (300s) is unavailable
        feat_df = feat_df.dropna(subset=self.FEATURE_NAMES).reset_index(drop=True)

        # Downcast features to float32 for 8 GB RAM efficiency
        for c in self.FEATURE_NAMES:
            feat_df[c] = feat_df[c].astype(np.float32)

        latest_usable_ts = pd.Timestamp(feat_df["timestamp"].iloc[-1]) if not feat_df.empty else None
        has_stale_tail = bool(latest_usable_ts is None or latest_usable_ts < latest_input_ts)

        meta = {
            "sampling_interval_sec": float(interval_sec),
            "horizon_steps": int(horizon_steps) if horizon_steps is not None else None,
            "usable_rows": int(len(feat_df)),
            "latest_input_timestamp": latest_input_ts.isoformat(),
            "latest_usable_timestamp": latest_usable_ts.isoformat() if latest_usable_ts is not None else None,
            "has_stale_tail": has_stale_tail,
        }
        return feat_df, meta


class ResourceRandomForestForecaster:
    """Resource-efficient RandomForestRegressor wrapper for CPU or RAM forecasting."""

    def __init__(
        self,
        target_col: str,
        target_unit: str,
        model_version: str,
        n_estimators: int = 100,
        max_depth: Optional[int] = 14,
        min_samples_leaf: int = 5,
        max_features: Any = "sqrt",
        random_state: int = 42,
        n_jobs: int = 1,
    ):
        self.target_col = target_col
        self.target_unit = target_unit
        self.model_version = model_version
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.max_features = max_features
        self.random_state = random_state
        self.n_jobs = n_jobs

        self.feature_names: List[str] = list(ForecastingFeatureBuilder.FEATURE_NAMES)
        self.model = RandomForestRegressor(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            min_samples_leaf=self.min_samples_leaf,
            max_features=self.max_features,
            random_state=self.random_state,
            n_jobs=self.n_jobs,
        )
        self.is_fitted: bool = False
        self.training_rows: int = 0
        self.created_at: Optional[str] = None

    def fit(self, X: pd.DataFrame, y: np.ndarray | pd.Series) -> "ResourceRandomForestForecaster":
        """Fit RandomForestRegressor using exact canonical feature ordering."""
        missing = [c for c in self.feature_names if c not in X.columns]
        if missing:
            raise ValueError(f"Missing features for training: {missing}")

        X_mat = X[self.feature_names].to_numpy(dtype=np.float32)
        y_vec = np.asarray(y, dtype=np.float32)
        if not np.isfinite(X_mat).all() or not np.isfinite(y_vec).all():
            raise ValueError("Training inputs contain NaN or infinite values.")

        self.model.fit(X_mat, y_vec)
        self.is_fitted = True
        self.training_rows = int(len(X_mat))
        self.created_at = datetime.now(timezone.utc).isoformat()
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """Generate predictions enforcing exact training feature order (never trains)."""
        if not self.is_fitted:
            raise RuntimeError("Forecaster model must be fitted or loaded before prediction.")
        if not isinstance(X, pd.DataFrame) or X.empty:
            raise ValueError("Prediction feature DataFrame must be non-empty.")

        missing = [c for c in self.feature_names if c not in X.columns]
        if missing:
            raise ValueError(f"Missing required prediction features: {missing}")

        X_mat = X[self.feature_names].to_numpy(dtype=np.float32)
        if not np.isfinite(X_mat).all():
            raise ValueError("Prediction features contain NaN or infinite values.")

        preds = self.model.predict(X_mat)
        return np.maximum(preds, 0.0).astype(np.float32)

    def save(self, filepath: str) -> str:
        """Persist trained forecaster via compressed Joblib."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted forecaster.")
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        joblib.dump(self, filepath, compress=3)
        return filepath

    @classmethod
    def load(cls, filepath: str) -> "ResourceRandomForestForecaster":
        """Load persisted forecaster from Joblib artifact."""
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Forecaster artifact not found: {filepath}")
        obj = joblib.load(filepath)
        if not isinstance(obj, cls):
            raise TypeError(f"Loaded artifact is not a ResourceRandomForestForecaster: {type(obj)}")
        return obj

