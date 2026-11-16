"""GreenOps Machine Learning Telemetry Time-Series Preprocessor.

Processes raw or historical telemetry DataFrames by deduplicating, validating
physical ranges, and generating chronological rolling and lag features for
downstream GreenOps AI/ML sustainability, energy estimation, and forecasting models.

Key Architectural Guarantees:
- Zero Data Leakage: All rolling statistics are strictly past-facing (center=False).
- Per-Server Isolation: Rolling windows and lag shifts are grouped strictly by server_id.
- Provenance Preservation: Original metrics and metadata are preserved alongside engineered features.
- Zero Synthetic Fabrication: Missing values are strictly kept as NaN for downstream handling.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.monitoring.engine.preprocessor")


class TelemetryMLPreprocessor:
    """Preprocesses raw telemetry data into structured feature sets for ML training."""

    DEFAULT_PERCENTAGE_COLUMNS: Sequence[str] = (
        "cpu_usage_percent",
        "cpu_utilization_percent",
        "memory_usage_percent",
        "memory_utilization_percent",
        "ram_utilization_percent",
        "memory_swap_percent",
        "ram_swap_percent",
        "disk_usage_percent",
        "disk_utilization_percent",
    )

    DEFAULT_NON_NEGATIVE_COLUMNS: Sequence[str] = (
        "cpu_context_switches",
        "cpu_interrupts",
        "memory_total_bytes",
        "ram_total_bytes",
        "memory_available_bytes",
        "ram_available_bytes",
        "memory_used_bytes",
        "ram_used_bytes",
        "memory_swap_total_bytes",
        "ram_swap_total_bytes",
        "memory_swap_used_bytes",
        "ram_swap_used_bytes",
        "disk_total_bytes",
        "disk_used_bytes",
        "disk_free_bytes",
        "disk_read_bytes",
        "disk_write_bytes",
        "disk_read_count",
        "disk_write_count",
        "network_bytes_sent",
        "network_bytes_recv",
        "network_in_bytes",
        "network_out_bytes",
        "network_tx_throughput_bps",
        "network_rx_throughput_bps",
        "network_upload_bytes_per_sec",
        "network_download_bytes_per_sec",
        "network_packets_sent",
        "network_packets_recv",
        "network_packets_sent_total",
        "network_packets_received_total",
        "network_err_in",
        "network_err_out",
        "network_drop_in",
        "network_drop_out",
    )

    DEFAULT_TARGET_METRICS: Sequence[Tuple[str, str]] = (
        ("cpu_usage_percent", "cpu_util"),
        ("cpu_utilization_percent", "cpu_util"),
        ("memory_usage_percent", "memory_util"),
        ("memory_utilization_percent", "memory_util"),
        ("network_tx_throughput_bps", "tx_throughput"),
        ("network_upload_bytes_per_sec", "tx_throughput"),
        ("network_rx_throughput_bps", "rx_throughput"),
        ("network_download_bytes_per_sec", "rx_throughput"),
        ("disk_read_bytes", "disk_read"),
        ("disk_write_bytes", "disk_write"),
    )

    def __init__(self, df: Optional[pd.DataFrame] = None) -> None:
        """Initialize preprocessor with optional baseline DataFrame.

        Args:
            df: Optional initial Pandas DataFrame of raw or flattened telemetry.
        """
        self.df: Optional[pd.DataFrame] = df.copy() if df is not None else None

    @classmethod
    def from_telemetry_batch(
        cls,
        batch: Sequence[Any],
    ) -> TelemetryMLPreprocessor:
        """Construct preprocessor instance directly from a batch of in-memory telemetry payloads.

        Extracts flat dictionary rows from each payload and builds an in-memory DataFrame
        without requiring disk serialization.
        """
        if not batch:
            return cls(pd.DataFrame())

        records: List[Dict[str, Any]] = []
        for item in batch:
            if hasattr(item, "to_flat_dict") and callable(item.to_flat_dict):
                records.append(item.to_flat_dict())
            elif hasattr(item, "model_dump") and callable(item.model_dump):
                records.append(item.model_dump(mode="json"))
            elif isinstance(item, dict):
                records.append(item)

        df = pd.DataFrame(records)
        logger.debug("Ingested in-memory batch of %d telemetry items into preprocessor DataFrame.", len(df))
        return cls(df)

    @classmethod
    def from_csv(cls, filepath: Union[str, Path]) -> TelemetryMLPreprocessor:
        """Construct preprocessor instance directly from a historical CSV dataset.

        Args:
            filepath: Path to the telemetry CSV file.

        Returns:
            TelemetryMLPreprocessor: Configured instance loaded with CSV records.
        """
        path = Path(filepath)
        if not path.exists() or path.stat().st_size == 0:
            logger.warning("Target CSV %s is missing or empty; initializing with empty DataFrame.", path)
            return cls(pd.DataFrame())

        try:
            # Parse NA values explicitly to ensure empty strings become np.nan (not 0 or string 'None')
            df = pd.read_csv(
                path,
                na_values=["", "None", "null", "NaN", "nan"],
                keep_default_na=True,
                encoding="utf-8",
            )
            logger.info("Loaded %d rows from historical CSV %s", len(df), path.name)
            return cls(df)
        except Exception as exc:
            logger.error("Failed to read historical CSV %s: %s", path, exc, exc_info=True)
            return cls(pd.DataFrame())

    def clean_and_normalize(
        self,
        df: Optional[pd.DataFrame] = None,
        keep_duplicate: str = "last",
    ) -> pd.DataFrame:
        """Clean, deduplicate, and validate telemetry time-series records.

        Guarantees:
        - Parses `timestamp_utc` as standard UTC timestamps.
        - Deduplicates records matching on `server_id` and `timestamp_utc`.
        - Sorts chronologically per host to guarantee monotonic time ordering.
        - Masks physically impossible metrics as `np.nan` rather than fabricating values.

        Args:
            df: Optional DataFrame to process. If None, operates on self.df.
            keep_duplicate: Which duplicate record to retain ('last', 'first', or False).

        Returns:
            pd.DataFrame: Cleaned and chronologically indexed DataFrame.
        """
        source_df = df if df is not None else self.df
        if source_df is None or source_df.empty:
            logger.warning("Empty DataFrame passed to clean_and_normalize.")
            return pd.DataFrame()

        cleaned: pd.DataFrame = source_df.copy()

        # 1. Timestamp Normalization
        ts_col: Optional[str] = None
        if "timestamp_utc" in cleaned.columns:
            ts_col = "timestamp_utc"
        elif "timestamp" in cleaned.columns:
            ts_col = "timestamp"

        if ts_col:
            cleaned["timestamp_utc"] = pd.to_datetime(cleaned[ts_col], utc=True, errors="coerce")
            if ts_col != "timestamp_utc" and ts_col in cleaned.columns:
                cleaned = cleaned.drop(columns=[ts_col])

        # 2. Per-Server Chronological Sorting & Deduplication
        sort_keys = [k for k in ["server_id", "timestamp_utc"] if k in cleaned.columns]
        if sort_keys:
            cleaned = cleaned.sort_values(by=sort_keys).reset_index(drop=True)
            cleaned = cleaned.drop_duplicates(subset=sort_keys, keep=keep_duplicate).reset_index(drop=True)

        # 3. Range Validation: Mask impossible percentages outside [0.0, 100.0] as NaN
        for col in self.DEFAULT_PERCENTAGE_COLUMNS:
            if col in cleaned.columns:
                cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                cleaned.loc[(cleaned[col] < 0.0) | (cleaned[col] > 100.0), col] = np.nan

        # 4. Range Validation: Mask negative counters and throughput as NaN
        for col in self.DEFAULT_NON_NEGATIVE_COLUMNS:
            if col in cleaned.columns:
                cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                cleaned.loc[cleaned[col] < 0, col] = np.nan

        return cleaned

    def engineer_features(
        self,
        df: Optional[pd.DataFrame] = None,
        rolling_windows: Sequence[int] = (5, 15),
        lags: Sequence[int] = (1, 2),
        include_volatility: bool = True,
        include_min_max: bool = False,
        target_metrics: Optional[Sequence[Tuple[str, str]]] = None,
    ) -> pd.DataFrame:
        """Generate rolling statistical windows and time-series lag features.

        Leakage Prevention Policy:
        - `center=False` is strictly enforced across all rolling windows so that
          only observations at time <= t are computed.
        - Lags use strictly positive shifts (t-1, t-2).
        - Transformations are grouped per `server_id` to prevent cross-host contamination.
        - Missing measurements are preserved as NaN without synthetic imputation.

        Args:
            df: Optional DataFrame to process. If None, operates on clean_and_normalize().
            rolling_windows: Sequence of integer window step sizes (e.g. 5, 15).
            lags: Sequence of integer lag step shifts (e.g. 1, 2).
            include_volatility: Whether to compute rolling standard deviation (volatility).
            include_min_max: Whether to compute rolling min and max values.
            target_metrics: Optional sequence of (source_column, alias_prefix) pairs.

        Returns:
            pd.DataFrame: Feature-enriched DataFrame with rolling and lag columns.
        """
        source_df = df if df is not None else self.clean_and_normalize()
        if source_df.empty:
            return pd.DataFrame()

        featured: pd.DataFrame = source_df.copy()
        group_key: Optional[str] = "server_id" if "server_id" in featured.columns else None
        metrics_to_process = target_metrics or self.DEFAULT_TARGET_METRICS

        for metric_col, alias in metrics_to_process:
            if metric_col not in featured.columns:
                continue

            featured[metric_col] = pd.to_numeric(featured[metric_col], errors="coerce")

            # Group operations strictly per server to prevent cross-server data leakage
            if group_key:
                grouped = featured.groupby(group_key)[metric_col]
            else:
                grouped = featured[metric_col]

            # Rolling window calculations (center=False strictly enforces past-only observations)
            for window in rolling_windows:
                featured[f"{alias}_roll_{window}m"] = grouped.transform(
                    lambda s: s.rolling(window=window, min_periods=1, center=False).mean()
                )
                if include_min_max:
                    featured[f"{alias}_min_{window}m"] = grouped.transform(
                        lambda s: s.rolling(window=window, min_periods=1, center=False).min()
                    )
                    featured[f"{alias}_max_{window}m"] = grouped.transform(
                        lambda s: s.rolling(window=window, min_periods=1, center=False).max()
                    )

            # Rolling volatility indicator (standard deviation for workload volatility)
            if include_volatility:
                featured[f"{alias}_std_5m"] = grouped.transform(
                    lambda s: s.rolling(window=5, min_periods=2, center=False).std()
                )

            # Time-series lags (strictly looking backward: t-1, t-2, etc.)
            for lag in lags:
                if lag <= 0:
                    raise ValueError(f"Lag must be a positive integer, got {lag}")
                featured[f"{alias}_lag_{lag}"] = grouped.transform(
                    lambda s: s.shift(lag)
                )

        return featured

    def impute_missing(
        self,
        df: Optional[pd.DataFrame] = None,
        strategy: str = "forward_fill",
        max_stale_steps: int = 3,
        columns: Optional[Sequence[str]] = None,
    ) -> pd.DataFrame:
        """Handle missing measurements with leak-free chronological strategies.

        Args:
            df: Optional DataFrame to process. If None, operates on clean_and_normalize().
            strategy: 'forward_fill' (bounded past-only ffill per server) or 'mask' (add missing indicator).
            max_stale_steps: Maximum consecutive missing steps to forward-fill before stopping.
            columns: Optional list of numeric columns to impute. Defaults to percentage & non-negative columns.

        Returns:
            pd.DataFrame: Imputed or mask-annotated DataFrame.
        """
        source_df = df if df is not None else self.clean_and_normalize()
        if source_df.empty:
            return pd.DataFrame()

        imputed: pd.DataFrame = source_df.copy()
        group_key: Optional[str] = "server_id" if "server_id" in imputed.columns else None
        target_cols = [
            c
            for c in (
                columns
                or list(self.DEFAULT_PERCENTAGE_COLUMNS)
                + list(self.DEFAULT_NON_NEGATIVE_COLUMNS)
            )
            if c in imputed.columns
        ]

        if strategy == "forward_fill":
            for col in target_cols:
                if group_key:
                    imputed[col] = imputed.groupby(group_key)[col].transform(
                        lambda s: s.ffill(limit=max_stale_steps)
                    )
                else:
                    imputed[col] = imputed[col].ffill(limit=max_stale_steps)
        elif strategy == "mask":
            for col in target_cols:
                imputed[f"{col}_is_missing"] = imputed[col].isna().astype(int)
        else:
            raise ValueError(
                f"Unknown imputation strategy '{strategy}'. Supported: 'forward_fill', 'mask'"
            )

        return imputed
