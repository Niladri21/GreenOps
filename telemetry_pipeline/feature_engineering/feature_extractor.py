"""Feature Engineering Engine for GreenOps ML datasets."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import FeatureEngineeringConfig

logger = logging.getLogger("greenops.telemetry_pipeline.features")


class TelemetryFeatureExtractor:
    """Extracts leak-free time-series features for downstream ML model training & inference.

    Architectural Guarantees:
    - Strictly past-facing rolling statistics (center=False).
    - Strictly positive lag shifts (t-1, t-2).
    - Grouped operations strictly per resource_id to prevent cross-server leakage.
    """

    PRIMARY_TARGET_METRICS: Sequence[Tuple[str, str]] = (
        ("cpu_utilization_percent", "cpu"),
        ("memory_utilization_percent", "mem"),
        ("disk_utilization_percent", "disk"),
        ("network_download_bytes_per_sec", "net_rx"),
        ("network_upload_bytes_per_sec", "net_tx"),
        ("disk_read_bytes_per_sec", "disk_read"),
        ("disk_write_bytes_per_sec", "disk_write"),
    )

    def __init__(self, config: Optional[FeatureEngineeringConfig] = None) -> None:
        self.config = config or FeatureEngineeringConfig()

    def extract_features(
        self,
        df: pd.DataFrame,
        *,
        rolling_windows: Optional[Sequence[int]] = None,
        lag_steps: Optional[Sequence[int]] = None,
        include_volatility: Optional[bool] = None,
        include_min_max: Optional[bool] = None,
        include_trends: Optional[bool] = None,
        include_temporal: Optional[bool] = None,
    ) -> pd.DataFrame:
        """Engineer temporal, rolling, lag, and domain features from telemetry DataFrame.

        Args:
            df: Normalized, cleaned DataFrame.
            rolling_windows: Window sizes in sample counts (e.g. [3, 6, 12]).
            lag_steps: Lag shift steps (e.g. [1, 2, 3]).
            include_volatility: Compute rolling standard deviation.
            include_min_max: Compute rolling min and max.
            include_trends: Compute delta trends (val[t] - val[t-1]).
            include_temporal: Extract hour, day_of_week, is_weekend.

        Returns:
            pd.DataFrame: Feature-enriched DataFrame.
        """
        if df.empty:
            return df.copy()

        windows = rolling_windows if rolling_windows is not None else self.config.rolling_windows
        lags = lag_steps if lag_steps is not None else self.config.lag_steps
        volatility = include_volatility if include_volatility is not None else self.config.include_volatility
        min_max = include_min_max if include_min_max is not None else self.config.include_min_max
        trends = include_trends if include_trends is not None else self.config.include_trends
        temporal = (
            include_temporal
            if include_temporal is not None
            else getattr(self.config, "include_temporal_features", True)
        )

        data = df.copy()
        if "timestamp_utc" in data.columns:
            data["timestamp_utc"] = pd.to_datetime(data["timestamp_utc"], utc=True)
            sort_cols = [c for c in ["resource_id", "timestamp_utc"] if c in data.columns]
            data = data.sort_values(by=sort_cols).reset_index(drop=True)

        group_key = "resource_id" if "resource_id" in data.columns else None
        new_cols: Dict[str, Any] = {}

        # 1. Temporal Features (cyclical & calendar)
        if temporal and "timestamp_utc" in data.columns:
            ts = data["timestamp_utc"]
            try:
                dow = ts.dt.day_of_week
            except AttributeError:
                dow = ts.dt.dayofweek
            new_cols["hour_of_day"] = ts.dt.hour
            new_cols["day_of_week"] = dow
            new_cols["is_weekend"] = dow.isin([5, 6]).astype(int)
            new_cols["minute_of_hour"] = ts.dt.minute

        # 2. Domain Infrastructure Indicators (Pressure Flags)
        if "memory_utilization_percent" in data.columns:
            new_cols["mem_high_pressure"] = (data["memory_utilization_percent"] > 85.0).astype(int)

        if "swap_utilization_percent" in data.columns:
            new_cols["swap_active"] = (pd.to_numeric(data["swap_utilization_percent"], errors="coerce") > 0.0).astype(int)

        if "cpu_utilization_percent" in data.columns:
            new_cols["cpu_high_pressure"] = (data["cpu_utilization_percent"] > 85.0).astype(int)
            new_cols["cpu_underutilized"] = (data["cpu_utilization_percent"] < 10.0).astype(int)

        # 3. Rolling Statistics, Lags, and Trends for core metrics
        for col_name, alias in self.PRIMARY_TARGET_METRICS:
            if col_name not in data.columns:
                continue

            series = pd.to_numeric(data[col_name], errors="coerce")
            data[col_name] = series

            grouped = data.groupby(group_key)[col_name] if group_key else data[col_name]

            # A. Rolling Windows (center=False strictly past-only)
            for w in windows:
                new_cols[f"{alias}_roll_mean_{w}"] = grouped.transform(
                    lambda s: s.rolling(window=w, min_periods=1, center=False).mean()
                )
                if min_max:
                    new_cols[f"{alias}_roll_min_{w}"] = grouped.transform(
                        lambda s: s.rolling(window=w, min_periods=1, center=False).min()
                    )
                    new_cols[f"{alias}_roll_max_{w}"] = grouped.transform(
                        lambda s: s.rolling(window=w, min_periods=1, center=False).max()
                    )

            # B. Volatility (rolling standard deviation)
            if volatility:
                new_cols[f"{alias}_std_6"] = grouped.transform(
                    lambda s: s.rolling(window=6, min_periods=2, center=False).std()
                ).fillna(0.0)

            # C. Lag Features (strictly t-1, t-2, etc.)
            for lag in lags:
                if lag <= 0:
                    raise ValueError(f"Lag must be strictly positive (got {lag}).")
                new_cols[f"{alias}_lag_{lag}"] = grouped.transform(lambda s: s.shift(lag))

            # D. Momentum Trends (first differences: val[t] - val[t-1])
            if trends:
                new_cols[f"{alias}_trend_diff"] = grouped.transform(lambda s: s.diff(1)).fillna(0.0)

        # Assign all engineered features efficiently
        if new_cols:
            features_df = pd.DataFrame(new_cols, index=data.index)
            data = pd.concat([data, features_df], axis=1)

        return data
