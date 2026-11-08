"""GreenOps Machine Learning Telemetry Preprocessor.

Processes raw or historical telemetry DataFrames by deduplicating, validating
physical ranges, and generating chronological rolling and lag features for
downstream GreenOps AI/ML sustainability and forecasting models.
"""

from __future__ import annotations

import logging
from typing import List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.monitoring.engine.preprocessor")


class TelemetryMLPreprocessor:
    """Preprocesses raw telemetry data into structured feature sets for ML training."""

    def __init__(self, df: Optional[pd.DataFrame] = None) -> None:
        """Initialize preprocessor with optional baseline DataFrame.

        Args:
            df: Optional initial Pandas DataFrame of raw or flattened telemetry.
        """
        self.df: Optional[pd.DataFrame] = df

    def clean_and_normalize(self, df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Clean, deduplicate, and validate telemetry time-series records.

        - Parses `timestamp_utc` as standard UTC timestamps.
        - Deduplicates records matching on `server_id` and `timestamp_utc`.
        - Sorts chronologically per host.
        - Masks physically impossible metrics as `NaN` rather than fabricating values.

        Args:
            df: Optional DataFrame to process. If None, operates on self.df.

        Returns:
            pd.DataFrame: Cleaned and chronologically indexed DataFrame.
        """
        source_df = df if df is not None else self.df
        if source_df is None or source_df.empty:
            logger.warning("Empty DataFrame passed to clean_and_normalize.")
            return pd.DataFrame()

        cleaned: pd.DataFrame = source_df.copy()

        # Parse timestamp column to standard UTC datetime
        if "timestamp_utc" in cleaned.columns:
            cleaned["timestamp_utc"] = pd.to_datetime(cleaned["timestamp_utc"], utc=True)
        elif "timestamp" in cleaned.columns:
            cleaned["timestamp_utc"] = pd.to_datetime(cleaned["timestamp"], utc=True)

        # Deduplicate records by server identity and timestamp
        subset_keys = [k for k in ["server_id", "timestamp_utc"] if k in cleaned.columns]
        if subset_keys:
            cleaned = cleaned.drop_duplicates(subset=subset_keys, keep="last")
            cleaned = cleaned.sort_values(by=subset_keys).reset_index(drop=True)

        # Range validation: mask physically impossible percentages (outside 0.0 - 100.0) as NaN
        percentage_columns: List[str] = [
            "cpu_usage_percent",
            "memory_usage_percent",
            "memory_swap_percent",
            "disk_usage_percent",
        ]
        for col in percentage_columns:
            if col in cleaned.columns:
                cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                cleaned.loc[(cleaned[col] < 0.0) | (cleaned[col] > 100.0), col] = np.nan

        # Range validation: mask negative byte or throughput values as NaN
        non_negative_columns: List[str] = [
            "memory_total_bytes",
            "memory_available_bytes",
            "memory_used_bytes",
            "disk_total_bytes",
            "disk_used_bytes",
            "disk_free_bytes",
            "network_bytes_sent",
            "network_bytes_recv",
            "network_tx_throughput_bps",
            "network_rx_throughput_bps",
        ]
        for col in non_negative_columns:
            if col in cleaned.columns:
                cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                cleaned.loc[cleaned[col] < 0, col] = np.nan

        return cleaned

    def engineer_features(self, df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Generate rolling statistical windows and time-series lag features.

        Calculates 5-sample and 15-sample rolling averages (approx. 5m and 15m at 60s cadence)
        and chronological lag features grouped by server_id.

        Explicit Policy: Missing measurements are preserved as NaN for downstream
        models to handle explicitly, avoiding artificial data fabrication.

        Args:
            df: Optional DataFrame to process. If None, operates on clean_and_normalize() result.

        Returns:
            pd.DataFrame: Feature-enriched DataFrame with rolling and lag columns.
        """
        source_df = df if df is not None else self.clean_and_normalize()
        if source_df.empty:
            return pd.DataFrame()

        featured: pd.DataFrame = source_df.copy()

        # Grouping key
        group_key = "server_id" if "server_id" in featured.columns else None

        # Core target columns for rolling statistics and lags
        target_metrics = [
            ("cpu_usage_percent", "cpu_util"),
            ("memory_usage_percent", "memory_util"),
            ("network_tx_throughput_bps", "tx_throughput"),
            ("network_rx_throughput_bps", "rx_throughput"),
        ]

        for metric_col, alias in target_metrics:
            if metric_col not in featured.columns:
                continue

            featured[metric_col] = pd.to_numeric(featured[metric_col], errors="coerce")

            # Grouped operations per host
            if group_key:
                grouped = featured.groupby(group_key)[metric_col]
            else:
                grouped = featured[metric_col]

            # Rolling 5-step (5-minute equivalent) and 15-step (15-minute equivalent) averages
            # min_periods=1 ensures early samples produce averages without requiring full window
            featured[f"{alias}_roll_5m"] = grouped.transform(
                lambda s: s.rolling(window=5, min_periods=1).mean()
            )
            featured[f"{alias}_roll_15m"] = grouped.transform(
                lambda s: s.rolling(window=15, min_periods=1).mean()
            )

            # Rolling standard deviation (volatility indicator for power surges)
            featured[f"{alias}_std_5m"] = grouped.transform(
                lambda s: s.rolling(window=5, min_periods=2).std()
            )

            # Time-series lags (t-1, t-2 steps back in time)
            featured[f"{alias}_lag_1"] = grouped.transform(lambda s: s.shift(1))
            featured[f"{alias}_lag_2"] = grouped.transform(lambda s: s.shift(2))

        return featured

