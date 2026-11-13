"""Tests for Preprocessing (Missing Data, Outlier Detection, and Scalers)."""

import numpy as np
import pandas as pd
import pytest

from telemetry_pipeline.preprocessing.missing_values import MissingValueHandler
from telemetry_pipeline.preprocessing.outlier_detection import OutlierDetector
from telemetry_pipeline.preprocessing.scaling import (
    MinMaxScaler,
    RobustScaler,
    StandardScaler,
    create_scaler,
)


def test_missing_values_bounded_forward_fill():
    handler = MissingValueHandler()
    df = pd.DataFrame({
        "resource_id": ["r1", "r1", "r1", "r1", "r1"],
        "cpu_utilization_percent": [10.0, np.nan, np.nan, np.nan, 50.0],
    })

    # Limit to 2 consecutive steps
    imputed = handler.process(
        df,
        strategy="forward_fill",
        max_stale_steps=2,
        columns=["cpu_utilization_percent"],
        add_indicators=True,
    )

    # index 0: 10.0, index 1: 10.0 (step 1), index 2: 10.0 (step 2), index 3: remains NaN (step 3), index 4: 50.0
    assert imputed.loc[1, "cpu_utilization_percent"] == 10.0
    assert imputed.loc[2, "cpu_utilization_percent"] == 10.0
    assert pd.isna(imputed.loc[3, "cpu_utilization_percent"])
    assert imputed.loc[4, "cpu_utilization_percent"] == 50.0
    assert "cpu_utilization_percent_is_missing" in imputed.columns


def test_missing_values_interpolation():
    handler = MissingValueHandler()
    df = pd.DataFrame({
        "resource_id": ["r1", "r1", "r1"],
        "cpu_utilization_percent": [10.0, np.nan, 30.0],
    })
    imputed = handler.process(df, strategy="interpolate", columns=["cpu_utilization_percent"])
    assert imputed.loc[1, "cpu_utilization_percent"] == 20.0


def test_outlier_detection_iqr_preserves_values_and_flags():
    detector = OutlierDetector()
    # Baseline normal values around 20, with one massive spike of 98.0
    df = pd.DataFrame({
        "resource_id": ["r1"] * 10,
        "cpu_utilization_percent": [20.0, 21.0, 19.5, 20.5, 20.0, 98.0, 20.0, 21.5, 19.0, 20.2],
    })

    flagged = detector.detect(df, method="iqr", columns=["cpu_utilization_percent"], iqr_multiplier=1.5)
    assert "cpu_utilization_percent_is_outlier" in flagged.columns
    # Check that original value was NOT deleted
    assert flagged.loc[5, "cpu_utilization_percent"] == 98.0
    # Check that outlier flag was set
    assert flagged.loc[5, "cpu_utilization_percent_is_outlier"] == 1
    assert flagged.loc[0, "cpu_utilization_percent_is_outlier"] == 0
    assert flagged.loc[5, "is_outlier_any"] == 1


def test_standard_scaler_and_inverse():
    scaler = StandardScaler()
    data = pd.DataFrame({
        "feat1": [10.0, 20.0, 30.0, 40.0, 50.0],
        "feat2": [100.0, 200.0, 300.0, 400.0, 500.0],
    })

    transformed = scaler.fit_transform(data)
    # Mean of z-score scaled columns should be approx 0, std approx 1
    np.testing.assert_allclose(transformed.mean(axis=0), [0.0, 0.0], atol=1e-7)
    np.testing.assert_allclose(transformed.std(ddof=0, axis=0), [1.0, 1.0], atol=1e-7)

    # Invertibility check
    inversed = scaler.inverse_transform(transformed)
    pd.testing.assert_frame_equal(inversed, data)


def test_minmax_scaler_bounds():
    scaler = MinMaxScaler(feature_range=(0.0, 1.0))
    data = pd.DataFrame({"cpu": [10.0, 20.0, 30.0, 40.0, 50.0]})
    scaled = scaler.fit_transform(data)
    assert scaled["cpu"].min() == 0.0
    assert scaled["cpu"].max() == 1.0


def test_robust_scaler_with_outlier():
    scaler = RobustScaler()
    data = pd.DataFrame({"metric": [10.0, 11.0, 12.0, 13.0, 1000.0]})
    scaled = scaler.fit_transform(data)
    # Median is 12.0, so centered value at index 2 must be 0.0
    assert scaled.loc[2, "metric"] == 0.0
