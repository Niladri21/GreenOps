"""Tests for Dataset Building, Splitting, and Data Leakage Prevention."""

from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest

from telemetry_pipeline.dataset.dataset_builder import DatasetBuilder
from telemetry_pipeline.dataset.dataset_splitter import DatasetSplitter, SplitStrategy


def test_chronological_splitting_leak_free_time_order():
    splitter = DatasetSplitter()
    base = datetime(2026, 11, 13, 0, 0, 0, tzinfo=timezone.utc)

    # 100 chronological hourly steps
    rows = []
    for i in range(100):
        rows.append({
            "resource_id": "r1",
            "timestamp_utc": base + timedelta(hours=i),
            "cpu_utilization_percent": float(i % 50),
        })
    df = pd.DataFrame(rows)

    split = splitter.split(df, train_ratio=0.70, val_ratio=0.15, test_ratio=0.15)

    assert len(split.train_df) == 70
    assert len(split.val_df) == 15
    assert len(split.test_df) == 15

    # Data Leakage Prevention Invariant:
    # Max timestamp in train must be strictly earlier than min timestamp in val
    # Max timestamp in val must be strictly earlier than min timestamp in test
    train_max = split.train_df["timestamp_utc"].max()
    val_min = split.val_df["timestamp_utc"].min()
    val_max = split.val_df["timestamp_utc"].max()
    test_min = split.test_df["timestamp_utc"].min()

    assert train_max < val_min
    assert val_max < test_min


def test_dataset_builder_separates_metadata_and_constructs_target():
    builder = DatasetBuilder()
    base = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)
    df = pd.DataFrame([
        {"resource_id": "r1", "timestamp_utc": base + timedelta(minutes=i), "cpu_utilization_percent": float(i * 10), "mem_util": float(i * 5)}
        for i in range(5)
    ])

    # Build matrix with 1-step forecast target
    ds = builder.build_matrix(df, target_column="cpu_utilization_percent", forecast_horizon_steps=1)

    assert "resource_id" not in ds.X.columns
    assert "timestamp_utc" not in ds.X.columns
    assert "resource_id" in ds.metadata.columns
    assert "timestamp_utc" in ds.metadata.columns
    assert ds.y is not None
    # For horizon=1, y at index 0 should be cpu at index 1 (10.0)
    assert ds.y.iloc[0] == 10.0
    assert ds.sample_count == 4  # last row dropped because future target t+1 doesn't exist yet


def test_scaler_fitted_strictly_on_train_split():
    splitter = DatasetSplitter()
    builder = DatasetBuilder()
    base = datetime(2026, 11, 13, 0, 0, 0, tzinfo=timezone.utc)

    # 100 samples
    rows = []
    for i in range(100):
        rows.append({
            "resource_id": "r1",
            "timestamp_utc": base + timedelta(hours=i),
            "cpu_utilization_percent": float(i * 2),  # 0 to 198
        })
    df = pd.DataFrame(rows)

    split = splitter.split(df, train_ratio=0.70, val_ratio=0.15, test_ratio=0.15)
    train_ds, val_ds, test_ds, scaler = builder.fit_transform_splits(
        split,
        scaler_type="minmax",
        feature_columns=["cpu_utilization_percent"],
    )

    # Scaler was fitted strictly on train (0 to 138), so train min=0, max=1
    assert train_ds.X["cpu_utilization_percent"].min() == 0.0
    assert train_ds.X["cpu_utilization_percent"].max() == 1.0

    # In val and test, values will be > 1.0 because test values are higher and scaler was NOT fitted on them!
    # This empirically proves NO data leakage from val/test into scaler fit!
    assert val_ds.X["cpu_utilization_percent"].max() > 1.0
    assert test_ds.X["cpu_utilization_percent"].max() > 1.0
