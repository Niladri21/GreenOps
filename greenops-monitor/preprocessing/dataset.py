"""GreenOps Monitor Dataset Preparation Module."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple

import pandas as pd

try:
    from preprocessing.cleaning import clean_telemetry_dataframe
    from preprocessing.features import (
        add_lag_features,
        add_rate_of_change,
        add_rolling_features,
        add_temporal_features,
    )
except ImportError:
    from greenops_monitor.preprocessing.cleaning import clean_telemetry_dataframe  # type: ignore
    from greenops_monitor.preprocessing.features import (  # type: ignore
        add_lag_features,
        add_rate_of_change,
        add_rolling_features,
        add_temporal_features,
    )

logger = logging.getLogger("greenops.monitor.preprocessing.dataset")

DEFAULT_METRIC_COLUMNS = [
    "cpu_usage_percent",
    "memory_usage_percent",
    "disk_usage_percent",
    "network_total_throughput_bps",
]


def build_feature_matrix(
    df: pd.DataFrame,
    metric_cols: Optional[List[str]] = None,
    lags: Optional[List[int]] = None,
    windows: Optional[List[int]] = None,
) -> pd.DataFrame:
    """Transform raw historical telemetry into an enriched feature matrix for ML pipelines.

    Args:
        df: Input raw telemetry DataFrame.
        metric_cols: Telemetry metrics to generate features for.
        lags: Time steps to lag. Default [1, 2, 3].
        windows: Rolling window widths. Default [3, 5].

    Returns:
        pd.DataFrame: Enriched feature matrix with NaN rows dropped.
    """
    if df.empty:
        return df.copy()

    metrics = metric_cols or DEFAULT_METRIC_COLUMNS
    lag_steps = lags or [1, 2, 3]
    window_sizes = windows or [3, 5]

    # 1. Clean
    cleaned = clean_telemetry_dataframe(df)

    # 2. Add temporal features
    with_temporal = add_temporal_features(cleaned)

    # 3. Add lag features
    with_lags = add_lag_features(with_temporal, columns=metrics, lags=lag_steps)

    # 4. Add rolling window aggregations
    with_rolling = add_rolling_features(with_lags, columns=metrics, windows=window_sizes)

    # 5. Add rate-of-change
    feature_matrix = add_rate_of_change(with_rolling, columns=metrics)

    # Drop early initial rows where lag generated NaNs
    return feature_matrix.dropna().reset_index(drop=True)


def split_time_series_dataset(
    df: pd.DataFrame,
    target_col: str = "cpu_usage_percent",
    feature_cols: Optional[List[str]] = None,
    test_ratio: float = 0.2,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    """Perform a strict chronological time-series train/test partition.

    Avoids lookahead bias and future data leakage by strictly partitioning on
    the chronological index without shuffling.

    Args:
        df: Enriched feature DataFrame.
        target_col: Target dependent variable column name.
        feature_cols: Explicit list of feature columns. If None, auto-selects numeric columns.
        test_ratio: Proportion of dataset reserved for testing (0.0 to 1.0).

    Returns:
        Tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
            (X_train, X_test, y_train, y_test)
    """
    if df.empty:
        raise ValueError("Cannot split an empty DataFrame.")

    if not 0.0 < test_ratio < 1.0:
        raise ValueError(f"test_ratio must be between 0.0 and 1.0, got {test_ratio}")

    if target_col not in df.columns:
        raise ValueError(f"Target column '{target_col}' not found in DataFrame.")

    # Determine feature column subset
    if feature_cols is not None:
        features = [c for c in feature_cols if c in df.columns and c != target_col]
    else:
        # Exclude non-numeric identity and timestamp columns
        excluded = {"server_id", "sample_id", "timestamp_utc", "hostname", "operating_system", target_col}
        features = [c for c in df.select_dtypes(include=["number"]).columns if c not in excluded]

    split_index = int(len(df) * (1.0 - test_ratio))
    if split_index <= 0 or split_index >= len(df):
        raise ValueError("Dataset too small for requested test_ratio split.")

    train_df = df.iloc[:split_index]
    test_df = df.iloc[split_index:]

    X_train = train_df[features].copy()
    y_train = train_df[target_col].copy()

    X_test = test_df[features].copy()
    y_test = test_df[target_col].copy()

    return X_train, X_test, y_train, y_test
