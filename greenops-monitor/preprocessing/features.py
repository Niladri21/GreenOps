"""GreenOps Monitor Feature Engineering Module."""

from __future__ import annotations

import logging
from typing import List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.monitor.preprocessing.features")


def add_temporal_features(
    df: pd.DataFrame,
    timestamp_col: str = "timestamp_utc",
) -> pd.DataFrame:
    """Extract temporal calendar features from UTC timestamps.

    Features generated:
    - hour_of_day: Integer [0, 23]
    - day_of_week: Integer [0, 6] (Monday=0, Sunday=6)
    - is_weekend: Binary flag [0, 1]

    Args:
        df: Input DataFrame.
        timestamp_col: Name of datetime column.

    Returns:
        pd.DataFrame: DataFrame enriched with temporal features.
    """
    if df.empty or timestamp_col not in df.columns:
        return df.copy()

    enriched = df.copy()
    ts_series = pd.to_datetime(enriched[timestamp_col], utc=True)

    enriched["hour_of_day"] = ts_series.dt.hour
    enriched["day_of_week"] = ts_series.dt.day_of_week
    enriched["is_weekend"] = enriched["day_of_week"].apply(lambda d: 1 if d >= 5 else 0)

    return enriched


def add_lag_features(
    df: pd.DataFrame,
    columns: List[str],
    lags: List[int],
) -> pd.DataFrame:
    """Generate historical time-lagged observation features.

    Args:
        df: Input DataFrame sorted chronologically.
        columns: Target metric columns to lag.
        lags: List of integer lag steps (e.g. [1, 2, 5]).

    Returns:
        pd.DataFrame: DataFrame augmented with lag columns.
    """
    if df.empty:
        return df.copy()

    enriched = df.copy()
    for col in columns:
        if col not in enriched.columns:
            continue
        for lag in lags:
            if lag <= 0:
                continue
            enriched[f"{col}_lag_{lag}"] = enriched[col].shift(lag)

    return enriched


def add_rolling_features(
    df: pd.DataFrame,
    columns: List[str],
    windows: List[int],
) -> pd.DataFrame:
    """Generate rolling window statistics without lookahead bias.

    Features generated per column:
    - {col}_roll_mean_{w}
    - {col}_roll_std_{w}
    - {col}_roll_min_{w}
    - {col}_roll_max_{w}

    Args:
        df: Input DataFrame sorted chronologically.
        columns: Target metric columns.
        windows: List of window sizes (e.g. [3, 5, 10]).

    Returns:
        pd.DataFrame: Augmented DataFrame.
    """
    if df.empty:
        return df.copy()

    enriched = df.copy()
    for col in columns:
        if col not in enriched.columns:
            continue
        for w in windows:
            if w <= 1:
                continue
            roll = enriched[col].rolling(window=w, min_periods=1)
            enriched[f"{col}_roll_mean_{w}"] = roll.mean()
            enriched[f"{col}_roll_std_{w}"] = roll.std().fillna(0.0)
            enriched[f"{col}_roll_min_{w}"] = roll.min()
            enriched[f"{col}_roll_max_{w}"] = roll.max()

    return enriched


def add_rate_of_change(
    df: pd.DataFrame,
    columns: List[str],
) -> pd.DataFrame:
    """Compute first-order differences (step-to-step derivative).

    Args:
        df: Input DataFrame.
        columns: Columns to compute deltas for.

    Returns:
        pd.DataFrame: Enriched DataFrame.
    """
    if df.empty:
        return df.copy()

    enriched = df.copy()
    for col in columns:
        if col in enriched.columns:
            enriched[f"{col}_diff"] = enriched[col].diff().fillna(0.0)

    return enriched
