"""Tests for GreenOps Monitor Preprocessing and Feature Engineering."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from preprocessing.cleaning import clean_telemetry_dataframe
from preprocessing.dataset import build_feature_matrix, split_time_series_dataset
from preprocessing.features import (
    add_lag_features,
    add_rate_of_change,
    add_rolling_features,
    add_temporal_features,
)


@pytest.fixture
def sample_telemetry_df() -> pd.DataFrame:
    """Generate a synthetic 20-step historical telemetry DataFrame."""
    dates = pd.date_range("2026-11-16 10:00:00", periods=20, freq="1min", tz="UTC")
    data = {
        "server_id": ["srv-alpha"] * 20,
        "sample_id": [f"samp-{i}" for i in range(20)],
        "timestamp_utc": dates,
        "collection_interval_seconds": [60] * 20,
        "cpu_usage_percent": [10.0 + i * 2.0 for i in range(20)],
        "memory_usage_percent": [40.0 + (i % 5) for i in range(20)],
        "disk_usage_percent": [65.0] * 20,
        "network_total_throughput_bps": [1024.0 * (i + 1) for i in range(20)],
    }
    return pd.DataFrame(data)


class TestPreprocessing:
    """Test suite for data cleaning, feature generation, and time-series splitting."""

    def test_clean_telemetry_dataframe_handles_inf_and_bounds(self) -> None:
        """Verify infinities are replaced and percentages clamped."""
        df_dirty = pd.DataFrame(
            {
                "sample_id": ["s1", "s2", "s3"],
                "cpu_usage_percent": [-10.0, 150.0, np.inf],
                "memory_used_bytes": [-500, 1000, 2000],
            }
        )
        cleaned = clean_telemetry_dataframe(df_dirty, fill_missing_strategy=None)
        assert cleaned["cpu_usage_percent"].iloc[0] == 0.0
        assert cleaned["cpu_usage_percent"].iloc[1] == 100.0
        assert pd.isna(cleaned["cpu_usage_percent"].iloc[2])
        assert cleaned["memory_used_bytes"].iloc[0] == 0.0

    def test_temporal_features(self, sample_telemetry_df: pd.DataFrame) -> None:
        """Verify hour, day of week, and weekend flags."""
        enriched = add_temporal_features(sample_telemetry_df)
        assert "hour_of_day" in enriched.columns
        assert "day_of_week" in enriched.columns
        assert "is_weekend" in enriched.columns
        assert enriched["hour_of_day"].iloc[0] == 10

    def test_lag_and_rolling_features(self, sample_telemetry_df: pd.DataFrame) -> None:
        """Verify lag and rolling feature generation."""
        lags = add_lag_features(sample_telemetry_df, columns=["cpu_usage_percent"], lags=[1, 2])
        assert "cpu_usage_percent_lag_1" in lags.columns
        assert "cpu_usage_percent_lag_2" in lags.columns
        assert pd.isna(lags["cpu_usage_percent_lag_1"].iloc[0])
        assert lags["cpu_usage_percent_lag_1"].iloc[1] == sample_telemetry_df["cpu_usage_percent"].iloc[0]

        rolling = add_rolling_features(sample_telemetry_df, columns=["cpu_usage_percent"], windows=[3])
        assert "cpu_usage_percent_roll_mean_3" in rolling.columns
        assert "cpu_usage_percent_roll_min_3" in rolling.columns
        assert "cpu_usage_percent_roll_max_3" in rolling.columns

    def test_time_series_train_test_split(self, sample_telemetry_df: pd.DataFrame) -> None:
        """Verify chronological partition without lookahead contamination."""
        feature_df = build_feature_matrix(sample_telemetry_df, lags=[1], windows=[2])
        X_train, X_test, y_train, y_test = split_time_series_dataset(
            feature_df, target_col="cpu_usage_percent", test_ratio=0.25
        )

        assert len(X_train) + len(X_test) == len(feature_df)
        assert len(y_train) == len(X_train)
        assert len(y_test) == len(X_test)
        # Sequential verification
        assert X_train.index[-1] < X_test.index[0]
