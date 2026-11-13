"""Chronological dataset splitting for GreenOps time-series telemetry."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from telemetry_pipeline.config.pipeline_config import DatasetConfig, SplitStrategy

logger = logging.getLogger("greenops.telemetry_pipeline.dataset.splitter")


@dataclass
class MLDatasetSplit:
    """Encapsulates chronologically split datasets and split provenance metadata."""

    train_df: pd.DataFrame
    val_df: pd.DataFrame
    test_df: pd.DataFrame
    train_range: Tuple[Optional[str], Optional[str]] = (None, None)
    val_range: Tuple[Optional[str], Optional[str]] = (None, None)
    test_range: Tuple[Optional[str], Optional[str]] = (None, None)
    strategy: str = "chronological"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total_rows(self) -> int:
        return len(self.train_df) + len(self.val_df) + len(self.test_df)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "total_rows": self.total_rows,
            "train_rows": len(self.train_df),
            "val_rows": len(self.val_df),
            "test_rows": len(self.test_df),
            "train_ratio": round(len(self.train_df) / max(1, self.total_rows), 4),
            "val_ratio": round(len(self.val_df) / max(1, self.total_rows), 4),
            "test_ratio": round(len(self.test_df) / max(1, self.total_rows), 4),
            "train_range": self.train_range,
            "val_range": self.val_range,
            "test_range": self.test_range,
            "strategy": self.strategy,
        }


class DatasetSplitter:
    """Partitions time-series telemetry without future data leakage."""

    def __init__(self, config: Optional[DatasetConfig] = None) -> None:
        self.config = config or DatasetConfig()

    def split(
        self,
        df: pd.DataFrame,
        *,
        strategy: Optional[SplitStrategy] = None,
        train_ratio: Optional[float] = None,
        val_ratio: Optional[float] = None,
        test_ratio: Optional[float] = None,
    ) -> MLDatasetSplit:
        """Execute chronological partition on telemetry DataFrame.

        Args:
            df: Feature-enriched DataFrame.
            strategy: CHRONOLOGICAL or GROUP_CHRONOLOGICAL.
            train_ratio: Proportion of oldest samples for training.
            val_ratio: Proportion of intermediate samples for validation.
            test_ratio: Proportion of newest samples for testing.

        Returns:
            MLDatasetSplit: Structured container with train, val, and test DataFrames.
        """
        if df.empty:
            empty_df = pd.DataFrame()
            return MLDatasetSplit(train_df=empty_df, val_df=empty_df, test_df=empty_df)

        strat = strategy or self.config.split_strategy
        tr = train_ratio if train_ratio is not None else self.config.train_ratio
        vr = val_ratio if val_ratio is not None else self.config.val_ratio
        te = test_ratio if test_ratio is not None else self.config.test_ratio

        data = df.copy()
        if "timestamp_utc" in data.columns:
            data["timestamp_utc"] = pd.to_datetime(data["timestamp_utc"], utc=True)
            sort_cols = [c for c in ["resource_id", "timestamp_utc"] if c in data.columns]
            data = data.sort_values(by=sort_cols).reset_index(drop=True)

        if strat == SplitStrategy.GROUP_CHRONOLOGICAL and "resource_id" in data.columns:
            train_parts: List[pd.DataFrame] = []
            val_parts: List[pd.DataFrame] = []
            test_parts: List[pd.DataFrame] = []

            for _, group in data.groupby("resource_id"):
                n = len(group)
                train_end = int(n * tr)
                val_end = train_end + int(n * vr)

                train_parts.append(group.iloc[:train_end])
                val_parts.append(group.iloc[train_end:val_end])
                test_parts.append(group.iloc[val_end:])

            train_df = pd.concat(train_parts, ignore_index=True) if train_parts else pd.DataFrame()
            val_df = pd.concat(val_parts, ignore_index=True) if val_parts else pd.DataFrame()
            test_df = pd.concat(test_parts, ignore_index=True) if test_parts else pd.DataFrame()

        else:
            # Global Chronological Split
            if "timestamp_utc" in data.columns:
                data = data.sort_values(by="timestamp_utc").reset_index(drop=True)
            n = len(data)
            train_end = int(n * tr)
            val_end = train_end + int(n * vr)

            train_df = data.iloc[:train_end].copy().reset_index(drop=True)
            val_df = data.iloc[train_end:val_end].copy().reset_index(drop=True)
            test_df = data.iloc[val_end:].copy().reset_index(drop=True)

        def _get_range(subset: pd.DataFrame) -> Tuple[Optional[str], Optional[str]]:
            if subset.empty or "timestamp_utc" not in subset.columns:
                return None, None
            ts = pd.to_datetime(subset["timestamp_utc"])
            return ts.min().isoformat(), ts.max().isoformat()

        return MLDatasetSplit(
            train_df=train_df,
            val_df=val_df,
            test_df=test_df,
            train_range=_get_range(train_df),
            val_range=_get_range(val_df),
            test_range=_get_range(test_df),
            strategy=strat.value if hasattr(strat, "value") else str(strat),
        )
