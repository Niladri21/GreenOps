"""Outlier detection algorithms for infrastructure telemetry time-series."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import OutlierConfig, OutlierMethod

logger = logging.getLogger("greenops.telemetry_pipeline.preprocessing.outliers")


class OutlierDetector:
    """Detects unusual infrastructure metrics using statistical and rolling window algorithms.

    Key Guarantee: Preserves original telemetry observations without deletion,
    annotating records with boolean indicator flags (`*_is_outlier`) and diagnostic scores.
    """

    DEFAULT_COLUMNS = [
        "cpu_utilization_percent",
        "memory_utilization_percent",
        "disk_utilization_percent",
        "network_download_bytes_per_sec",
        "network_upload_bytes_per_sec",
    ]

    def __init__(self, config: Optional[OutlierConfig] = None) -> None:
        self.config = config or OutlierConfig()

    def detect(
        self,
        df: pd.DataFrame,
        *,
        method: Optional[Union[str, OutlierMethod]] = None,
        columns: Optional[Sequence[str]] = None,
        iqr_multiplier: Optional[float] = None,
        zscore_threshold: Optional[float] = None,
        rolling_window: Optional[int] = None,
    ) -> pd.DataFrame:
        """Execute outlier detection on specified columns, appending indicator columns.

        Args:
            df: Input DataFrame.
            method: Detection algorithm (iqr, zscore, rolling, thresholds).
            columns: List of columns to evaluate.
            iqr_multiplier: Multiplier for IQR bounds (e.g. 1.5).
            zscore_threshold: Z-score threshold (e.g. 3.0).
            rolling_window: Rolling window step count for rolling method.

        Returns:
            pd.DataFrame: DataFrame with appended `*_is_outlier` flags and `outlier_count_total`.
        """
        if df.empty:
            return df.copy()

        m = OutlierMethod(method) if method else self.config.method
        k_iqr = iqr_multiplier if iqr_multiplier is not None else self.config.iqr_multiplier
        z_thresh = zscore_threshold if zscore_threshold is not None else self.config.zscore_threshold
        r_win = rolling_window if rolling_window is not None else self.config.rolling_window

        result = df.copy()
        target_cols = [c for c in (columns or self.DEFAULT_COLUMNS) if c in result.columns]
        group_key = "resource_id" if "resource_id" in result.columns else None

        flag_columns: List[str] = []

        for col in target_cols:
            series = pd.to_numeric(result[col], errors="coerce")
            flag_col = f"{col}_is_outlier"
            flag_columns.append(flag_col)

            if m == OutlierMethod.IQR:
                if group_key:
                    # Grouped IQR
                    def _iqr_flag(s: pd.Series) -> pd.Series:
                        valid = s.dropna()
                        if len(valid) < 4:
                            return pd.Series(0, index=s.index)
                        q1 = valid.quantile(0.25)
                        q3 = valid.quantile(0.75)
                        iqr = q3 - q1
                        if iqr == 0:
                            return pd.Series(0, index=s.index)
                        lower = q1 - (k_iqr * iqr)
                        upper = q3 + (k_iqr * iqr)
                        return ((s < lower) | (s > upper)).astype(int)

                    result[flag_col] = result.groupby(group_key)[col].transform(_iqr_flag)
                else:
                    valid = series.dropna()
                    if len(valid) >= 4:
                        q1 = valid.quantile(0.25)
                        q3 = valid.quantile(0.75)
                        iqr = q3 - q1
                        lower = q1 - (k_iqr * iqr)
                        upper = q3 + (k_iqr * iqr)
                        result[flag_col] = ((series < lower) | (series > upper)).astype(int)
                    else:
                        result[flag_col] = 0

            elif m == OutlierMethod.ZSCORE:
                if group_key:
                    def _z_flag(s: pd.Series) -> pd.Series:
                        std = s.std()
                        if pd.isna(std) or std == 0:
                            return pd.Series(0, index=s.index)
                        mean = s.mean()
                        z = (s - mean).abs() / std
                        return (z > z_thresh).astype(int)

                    result[flag_col] = result.groupby(group_key)[col].transform(_z_flag)
                else:
                    std = series.std()
                    if pd.notna(std) and std > 0:
                        mean = series.mean()
                        z = (series - mean).abs() / std
                        result[flag_col] = (z > z_thresh).astype(int)
                    else:
                        result[flag_col] = 0

            elif m == OutlierMethod.ROLLING:
                # Rolling mean +/- 3*rolling std (strictly past-only)
                if group_key:
                    def _roll_flag(s: pd.Series) -> pd.Series:
                        r_mean = s.rolling(window=r_win, min_periods=3, center=False).mean()
                        r_std = s.rolling(window=r_win, min_periods=3, center=False).std()
                        diff = (s - r_mean).abs()
                        return (diff > (3.0 * r_std)).astype(int)

                    result[flag_col] = result.groupby(group_key)[col].transform(_roll_flag)
                else:
                    r_mean = series.rolling(window=r_win, min_periods=3, center=False).mean()
                    r_std = series.rolling(window=r_win, min_periods=3, center=False).std()
                    diff = (series - r_mean).abs()
                    result[flag_col] = (diff > (3.0 * r_std)).astype(int)

            elif m == OutlierMethod.THRESHOLDS:
                # Absolute infrastructure spike thresholds (e.g. CPU > 95%, Network > 80% bandwidth)
                if "cpu" in col:
                    result[flag_col] = (series > 95.0).astype(int)
                elif "memory" in col:
                    result[flag_col] = (series > 95.0).astype(int)
                elif "disk" in col:
                    result[flag_col] = (series > 95.0).astype(int)
                else:
                    result[flag_col] = 0

        # Composite outlier indicator
        if flag_columns:
            result["outlier_count_total"] = result[flag_columns].sum(axis=1)
            result["is_outlier_any"] = (result["outlier_count_total"] > 0).astype(int)

        return result
