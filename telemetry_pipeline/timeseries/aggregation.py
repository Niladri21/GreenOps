"""Rate-safe time-series aggregation for GreenOps infrastructure telemetry."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.telemetry_pipeline.timeseries.aggregation")


class TimeSeriesAggregator:
    """Executes mathematically valid aggregations across time windows.

    Mathematical Invariant: Percentages and throughput rates are aggregated using
    mean, min, max, std, or median. Sum is strictly restricted to event counts.
    """

    PERCENTAGE_COLUMNS = [
        "cpu_utilization_percent",
        "memory_utilization_percent",
        "disk_utilization_percent",
        "swap_utilization_percent",
    ]

    RATE_COLUMNS = [
        "network_download_bytes_per_sec",
        "network_upload_bytes_per_sec",
        "disk_read_bytes_per_sec",
        "disk_write_bytes_per_sec",
        "disk_read_ops",
        "disk_write_ops",
    ]

    COUNTER_COLUMNS = [
        "network_packets_received",
        "network_packets_sent",
        "network_errors_in",
        "network_errors_out",
        "network_dropped_in",
        "network_dropped_out",
    ]

    def aggregate_window(
        self,
        df: pd.DataFrame,
        window_rule: str = "5min",
        *,
        metrics: Optional[Sequence[str]] = None,
        include_min_max: bool = True,
        include_std: bool = True,
    ) -> pd.DataFrame:
        """Aggregate time-series telemetry into regular time windows.

        Args:
            df: Cleaned and normalized DataFrame with 'timestamp_utc' and 'resource_id'.
            window_rule: Pandas frequency string (e.g. '1min', '5min', '15min', '1h').
            metrics: Subset of metrics to aggregate (defaults to all numeric columns).
            include_min_max: Whether to compute window min and max columns.
            include_std: Whether to compute window standard deviation.

        Returns:
            pd.DataFrame: Window-aggregated DataFrame grouped by resource_id and window start.
        """
        if df.empty:
            return pd.DataFrame()

        data = df.copy()
        if "timestamp_utc" not in data.columns or "resource_id" not in data.columns:
            raise ValueError("DataFrame must contain 'timestamp_utc' and 'resource_id' columns.")

        data["timestamp_utc"] = pd.to_datetime(data["timestamp_utc"], utc=True)
        data = data.sort_values(by=["resource_id", "timestamp_utc"]).reset_index(drop=True)

        target_metrics = list(metrics) if metrics else [
            c for c in data.select_dtypes(include=[np.number]).columns
            if c not in ["timestamp_utc", "resource_id"]
        ]

        # Build aggregation dictionary respecting rate-safety
        agg_dict: Dict[str, List[Union[str, Callable]]] = {}
        for col in target_metrics:
            if col in self.PERCENTAGE_COLUMNS or col in self.RATE_COLUMNS:
                funcs: List[Union[str, Callable]] = ["mean"]
                if include_min_max:
                    funcs.extend(["min", "max"])
                if include_std:
                    funcs.append("std")
                agg_dict[col] = funcs
            elif col in self.COUNTER_COLUMNS:
                # Cumulative counters: last observation represents latest state
                funcs = ["max"]
                agg_dict[col] = funcs
            else:
                funcs = ["mean"]
                if include_min_max:
                    funcs.extend(["min", "max"])
                agg_dict[col] = funcs

        # Perform grouped time resample
        results: List[pd.DataFrame] = []
        for res_id, group in data.groupby("resource_id"):
            group_indexed = group.set_index("timestamp_utc")
            resampled = group_indexed[target_metrics].resample(window_rule).agg(agg_dict)

            # Flatten multi-index column names
            flat_cols: List[str] = []
            for col, stat in resampled.columns:
                flat_cols.append(f"{col}_{stat}")
            resampled.columns = pd.Index(flat_cols)

            resampled["resource_id"] = res_id
            resampled = resampled.reset_index()
            results.append(resampled)

        if not results:
            return pd.DataFrame()

        final_df = pd.concat(results, ignore_index=True)
        final_df = final_df.sort_values(by=["resource_id", "timestamp_utc"]).reset_index(drop=True)
        return final_df
