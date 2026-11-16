"""Tests for Time-Series Aggregation, Resampling, and Feature Engineering."""

from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest

from telemetry_pipeline.feature_engineering.feature_extractor import TelemetryFeatureExtractor
from telemetry_pipeline.timeseries.aggregation import TimeSeriesAggregator
from telemetry_pipeline.timeseries.resampling import TimeSeriesResampler


def test_rate_safe_aggregation_never_sums_percentages():
    aggregator = TimeSeriesAggregator()
    base_time = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)

    # 5 samples within the same 5-minute bucket
    rows = []
    for i in range(5):
        rows.append({
            "resource_id": "srv-1",
            "timestamp_utc": base_time + timedelta(seconds=i * 30),
            "cpu_utilization_percent": 20.0,
            "network_download_bytes_per_sec": 1000.0,
        })
    df = pd.DataFrame(rows)

    agg_df = aggregator.aggregate_window(df, window_rule="5min")

    # Invariant: Must NOT sum 20% * 5 = 100%! Must average to 20.0%
    assert agg_df["cpu_utilization_percent_mean"].iloc[0] == 20.0
    assert agg_df["network_download_bytes_per_sec_mean"].iloc[0] == 1000.0
    assert "cpu_utilization_percent_min" in agg_df.columns
    assert "cpu_utilization_percent_max" in agg_df.columns


def test_time_series_resampling_and_gap_detection():
    resampler = TimeSeriesResampler()
    base = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)

    # Sequence with a 60-second gap between sample 1 and 2 (expected interval is 5s)
    df = pd.DataFrame([
        {"resource_id": "r1", "timestamp_utc": base, "cpu_utilization_percent": 10.0},
        {"resource_id": "r1", "timestamp_utc": base + timedelta(seconds=5), "cpu_utilization_percent": 12.0},
        {"resource_id": "r1", "timestamp_utc": base + timedelta(seconds=65), "cpu_utilization_percent": 15.0},
    ])

    gaps = resampler.detect_sampling_gaps(df, expected_interval_seconds=5.0, gap_multiplier=2.0)
    assert len(gaps) == 1
    assert gaps[0]["duration_seconds"] == 60.0
    assert gaps[0]["estimated_missing_samples"] >= 10


def test_feature_extractor_rolling_and_lags_zero_leakage():
    extractor = TelemetryFeatureExtractor()
    base = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)

    # 10 sequential steps
    rows = []
    for i in range(10):
        rows.append({
            "resource_id": "r1",
            "timestamp_utc": base + timedelta(minutes=i),
            "cpu_utilization_percent": float(i * 10),  # 0, 10, 20, 30, ...
        })
    df = pd.DataFrame(rows)

    featured = extractor.extract_features(df, rolling_windows=[3], lag_steps=[1, 2])

    # Check lag 1 (at index 0 must be NaN, at index 1 must be 0.0, at index 2 must be 10.0)
    assert pd.isna(featured.loc[0, "cpu_lag_1"])
    assert featured.loc[1, "cpu_lag_1"] == 0.0
    assert featured.loc[2, "cpu_lag_1"] == 10.0

    # Check rolling mean 3 (past-only center=False):
    # At index 2: mean(0, 10, 20) = 10.0
    # At index 3: mean(10, 20, 30) = 20.0
    assert featured.loc[2, "cpu_roll_mean_3"] == 10.0
    assert featured.loc[3, "cpu_roll_mean_3"] == 20.0

    # Check temporal features
    assert "hour_of_day" in featured.columns
    assert "day_of_week" in featured.columns
    assert "is_weekend" in featured.columns
