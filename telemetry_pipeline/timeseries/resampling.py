"""Time-series grid alignment and sampling cadence gap analysis."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.telemetry_pipeline.timeseries.resampling")


class TimeSeriesResampler:
    """Aligns asynchronous telemetry samples onto regular time grids and audits intervals."""

    def resample_to_grid(
        self,
        df: pd.DataFrame,
        freq: str = "5s",
        *,
        aggregation: str = "mean",
    ) -> pd.DataFrame:
        """Resample time-series telemetry to uniform frequency grid per resource.

        Args:
            df: DataFrame containing 'timestamp_utc' and 'resource_id'.
            freq: Pandas frequency alias (e.g. '5s', '1min').
            aggregation: Aggregation for downsampling ('mean', 'first', 'last').

        Returns:
            pd.DataFrame: Grid-aligned DataFrame.
        """
        if df.empty:
            return df.copy()

        data = df.copy()
        data["timestamp_utc"] = pd.to_datetime(data["timestamp_utc"], utc=True)
        data = data.sort_values(by=["resource_id", "timestamp_utc"]).reset_index(drop=True)

        numeric_cols = [
            c for c in data.select_dtypes(include=[np.number]).columns
            if c not in ["timestamp_utc", "resource_id"]
        ]

        results: List[pd.DataFrame] = []
        for res_id, group in data.groupby("resource_id"):
            indexed = group.set_index("timestamp_utc")
            resampled = getattr(indexed[numeric_cols].resample(freq), aggregation)()
            resampled["resource_id"] = res_id
            resampled = resampled.reset_index()
            results.append(resampled)

        if not results:
            return pd.DataFrame()

        out = pd.concat(results, ignore_index=True)
        return out.sort_values(by=["resource_id", "timestamp_utc"]).reset_index(drop=True)

    def detect_sampling_gaps(
        self,
        df: pd.DataFrame,
        expected_interval_seconds: float = 5.0,
        gap_multiplier: float = 2.5,
    ) -> List[Dict[str, Any]]:
        """Identify intervals where consecutive telemetry observations were dropped or delayed.

        Args:
            df: DataFrame containing 'timestamp_utc' and 'resource_id'.
            expected_interval_seconds: Nominal collection cadence.
            gap_multiplier: Multiplier defining a gap threshold (e.g. 2.5 * 5s = 12.5s).

        Returns:
            List of detected gap records with start, end, and duration_seconds.
        """
        if df.empty or len(df) < 2:
            return []

        data = df.copy()
        data["timestamp_utc"] = pd.to_datetime(data["timestamp_utc"], utc=True)
        threshold = expected_interval_seconds * gap_multiplier

        gaps: List[Dict[str, Any]] = []
        for res_id, group in data.groupby("resource_id"):
            sorted_ts = group["timestamp_utc"].sort_values().reset_index(drop=True)
            deltas = sorted_ts.diff().dt.total_seconds()

            gap_indices = deltas[deltas > threshold].index
            for idx in gap_indices:
                gap_start = sorted_ts.iloc[idx - 1]
                gap_end = sorted_ts.iloc[idx]
                duration = float(deltas.iloc[idx])
                missing_approx = int(round(duration / expected_interval_seconds)) - 1

                gaps.append({
                    "resource_id": str(res_id),
                    "gap_start": gap_start.isoformat(),
                    "gap_end": gap_end.isoformat(),
                    "duration_seconds": duration,
                    "estimated_missing_samples": max(1, missing_approx),
                })

        return gaps
