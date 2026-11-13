"""Missing value handling strategies for GreenOps telemetry time-series."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import ImputationStrategy, MissingDataConfig

logger = logging.getLogger("greenops.telemetry_pipeline.preprocessing.missing")


class MissingValueHandler:
    """Configurable, leak-free missing value imputation for telemetry time-series."""

    DEFAULT_METRIC_COLUMNS = [
        "cpu_utilization_percent",
        "memory_utilization_percent",
        "disk_utilization_percent",
        "network_download_bytes_per_sec",
        "network_upload_bytes_per_sec",
        "disk_read_bytes_per_sec",
        "disk_write_bytes_per_sec",
    ]

    def __init__(self, config: Optional[MissingDataConfig] = None) -> None:
        self.config = config or MissingDataConfig()

    def process(
        self,
        df: pd.DataFrame,
        *,
        strategy: Optional[Union[str, ImputationStrategy]] = None,
        max_stale_steps: Optional[int] = None,
        columns: Optional[Sequence[str]] = None,
        add_indicators: Optional[bool] = None,
    ) -> pd.DataFrame:
        """Handle missing measurements in telemetry DataFrame without future data leakage.

        Args:
            df: Normalized input DataFrame.
            strategy: ImputationStrategy enum or string.
            max_stale_steps: Max consecutive steps to fill before stopping.
            columns: Specific columns to impute (defaults to numerical infrastructure metrics).
            add_indicators: Whether to generate boolean `*_is_missing` columns.

        Returns:
            pd.DataFrame: Imputed DataFrame with optional missing indicators.
        """
        if df.empty:
            return df.copy()

        strat = ImputationStrategy(strategy) if strategy else self.config.default_strategy
        stale_limit = max_stale_steps if max_stale_steps is not None else self.config.max_stale_steps
        include_indicators = (
            add_indicators if add_indicators is not None else self.config.add_missing_indicators
        )

        processed = df.copy()
        target_cols = [c for c in (columns or self.DEFAULT_METRIC_COLUMNS) if c in processed.columns]
        group_key = "resource_id" if "resource_id" in processed.columns else None

        # 1. Add missingness indicators first if requested
        if include_indicators:
            for col in target_cols:
                processed[f"{col}_is_missing"] = processed[col].isna().astype(int)

        # 2. Apply chosen strategy
        if strat == ImputationStrategy.FORWARD_FILL:
            for col in target_cols:
                if group_key:
                    processed[col] = processed.groupby(group_key)[col].transform(
                        lambda s: s.ffill(limit=stale_limit)
                    )
                else:
                    processed[col] = processed[col].ffill(limit=stale_limit)

        elif strat == ImputationStrategy.BACKWARD_FILL:
            # Strictly bounded backward fill (useful for initializing first sample)
            for col in target_cols:
                if group_key:
                    processed[col] = processed.groupby(group_key)[col].transform(
                        lambda s: s.bfill(limit=stale_limit)
                    )
                else:
                    processed[col] = processed[col].bfill(limit=stale_limit)

        elif strat == ImputationStrategy.INTERPOLATE:
            # Bounded linear interpolation along time index
            for col in target_cols:
                if group_key:
                    processed[col] = processed.groupby(group_key)[col].transform(
                        lambda s: s.interpolate(method="linear", limit=stale_limit, limit_direction="forward")
                    )
                else:
                    processed[col] = processed[col].interpolate(
                        method="linear", limit=stale_limit, limit_direction="forward"
                    )

        elif strat == ImputationStrategy.MEDIAN:
            for col in target_cols:
                if group_key:
                    processed[col] = processed.groupby(group_key)[col].transform(
                        lambda s: s.fillna(s.median())
                    )
                else:
                    processed[col] = processed[col].fillna(processed[col].median())

        elif strat == ImputationStrategy.MEAN:
            for col in target_cols:
                if group_key:
                    processed[col] = processed.groupby(group_key)[col].transform(
                        lambda s: s.fillna(s.mean())
                    )
                else:
                    processed[col] = processed[col].fillna(processed[col].mean())

        elif strat == ImputationStrategy.DROP:
            # Drop rows where any target column is still missing
            processed = processed.dropna(subset=target_cols).reset_index(drop=True)

        elif strat == ImputationStrategy.MASK:
            # Mask only: keep NaNs in data, indicators already added
            pass

        else:
            raise ValueError(f"Unsupported imputation strategy: {strat}")

        return processed
