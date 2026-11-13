"""
Base Dataset Adapter for GreenOps ML Module.
Provides standard interface and memory-efficient utilities for dataset loaders.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import os
import pandas as pd
import numpy as np


class BaseDatasetAdapter(ABC):
    """Abstract base class for raw dataset ingestion adapters."""

    def __init__(self, raw_data_dir: str):
        self.raw_data_dir = raw_data_dir
        if not os.path.exists(raw_data_dir):
            raise FileNotFoundError(f"Raw data directory does not exist: {raw_data_dir}")

    @abstractmethod
    def discover_files(self) -> List[str]:
        """Discover all raw data files belonging to this dataset."""
        pass

    @abstractmethod
    def inspect(self) -> Dict[str, Any]:
        """Inspect datasets, schema, rows, sampling intervals, and units."""
        pass

    @abstractmethod
    def load_and_clean(self) -> Dict[str, pd.DataFrame]:
        """Load, clean, and return cleaned DataFrames."""
        pass

    @abstractmethod
    def save_processed(self, output_dir: str) -> Dict[str, str]:
        """Save cleaned DataFrames into ml/data/processed/."""
        pass

    @staticmethod
    def downcast_numeric(df: pd.DataFrame) -> pd.DataFrame:
        """
        Memory-efficient downcasting of 64-bit numeric columns to 32-bit.
        Critical for 8 GB RAM systems.
        """
        for col in df.columns:
            dtype = df[col].dtype
            if pd.api.types.is_float_dtype(dtype) and dtype != np.float32:
                df[col] = df[col].astype(np.float32)
            elif pd.api.types.is_integer_dtype(dtype) and dtype != np.int32:
                df[col] = df[col].astype(np.int32)
        return df

    @staticmethod
    def calculate_sampling_interval(df: pd.DataFrame, time_col: str = "timestamp") -> float:
        """Calculate modal sampling interval in seconds from timestamps."""
        if time_col not in df.columns or len(df) < 2:
            return 0.0
        ts = pd.to_datetime(df[time_col])
        diffs = ts.diff().dropna()
        if len(diffs) == 0:
            return 0.0
        mode_val = diffs.mode()
        if len(mode_val) == 0:
            return float(diffs.median().total_seconds())
        return float(mode_val.iloc[0].total_seconds())

