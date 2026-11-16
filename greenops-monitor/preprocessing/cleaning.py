"""GreenOps Monitor Preprocessing Data Cleaning Module."""

from __future__ import annotations

import logging
from typing import List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.monitor.preprocessing.cleaning")

PERCENTAGE_COLUMNS = [
    "cpu_usage_percent",
    "memory_usage_percent",
    "disk_usage_percent",
]

NON_NEGATIVE_COLUMNS = [
    "cpu_physical_cores",
    "cpu_logical_cores",
    "cpu_frequency_mhz",
    "memory_total_bytes",
    "memory_used_bytes",
    "memory_available_bytes",
    "disk_total_bytes",
    "disk_used_bytes",
    "disk_free_bytes",
    "network_bytes_sent",
    "network_bytes_recv",
    "network_packets_sent",
    "network_packets_recv",
    "network_tx_throughput_bps",
    "network_rx_throughput_bps",
    "network_total_throughput_bps",
    "uptime_seconds",
]


def clean_telemetry_dataframe(
    df: pd.DataFrame,
    drop_duplicates: bool = True,
    fill_missing_strategy: Optional[str] = "ffill",
) -> pd.DataFrame:
    """Clean and sanitize a historical telemetry DataFrame.

    Operations performed:
    1. Replaces infinite values (np.inf, -np.inf) with np.nan.
    2. Drops duplicate measurements by sample_id or timestamp_utc.
    3. Clamps percentage columns strictly between 0.0 and 100.0.
    4. Enforces non-negativity on capacity, counter, and throughput metrics.
    5. Optionally forward-fills transient nulls without forward-looking data leakage.

    Args:
        df: Input raw DataFrame.
        drop_duplicates: Whether to remove duplicate sample events.
        fill_missing_strategy: Method for handling nulls ('ffill', 'bfill', or None).

    Returns:
        pd.DataFrame: Cleaned and formatted DataFrame.
    """
    if df.empty:
        return df.copy()

    cleaned = df.copy()

    # 1. Replace infinities
    cleaned = cleaned.replace([np.inf, -np.inf], np.nan)

    # 2. Drop duplicates
    if drop_duplicates:
        if "sample_id" in cleaned.columns:
            cleaned = cleaned.drop_duplicates(subset=["sample_id"], keep="first")
        elif "timestamp_utc" in cleaned.columns:
            cleaned = cleaned.drop_duplicates(subset=["timestamp_utc"], keep="first")

    # 3. Enforce percentage bounds
    for col in PERCENTAGE_COLUMNS:
        if col in cleaned.columns:
            cleaned[col] = cleaned[col].astype(float).clip(lower=0.0, upper=100.0)

    # 4. Enforce non-negativity
    for col in NON_NEGATIVE_COLUMNS:
        if col in cleaned.columns:
            cleaned[col] = cleaned[col].astype(float).clip(lower=0.0)

    # 5. Handle missing values
    if fill_missing_strategy == "ffill":
        cleaned = cleaned.ffill()
    elif fill_missing_strategy == "bfill":
        cleaned = cleaned.bfill()

    return cleaned
