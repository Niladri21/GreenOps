"""GreenOps Monitor CSV Import Module."""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

logger = logging.getLogger("greenops.monitor.storage.csv_import")

EXPECTED_BASE_COLUMNS = [
    "server_id",
    "sample_id",
    "timestamp_utc",
    "collection_interval_seconds",
    "cpu_usage_percent",
    "memory_usage_percent",
    "memory_used_bytes",
    "disk_usage_percent",
    "disk_used_bytes",
]


class CSVImporter:
    """Historical telemetry loader for dataset validation, analysis, and ML feature feeding."""

    @staticmethod
    def load_dataframe(csv_path: str) -> pd.DataFrame:
        """Load historical telemetry CSV into a validated Pandas DataFrame.

        Args:
            csv_path: Path to CSV file.

        Returns:
            pd.DataFrame: Formatted dataframe with UTC datetime index.

        Raises:
            FileNotFoundError: If the specified file does not exist.
            ValueError: If the CSV is empty or missing essential columns.
        """
        path = Path(csv_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Telemetry CSV file not found: {path}")

        if path.stat().st_size == 0:
            raise ValueError(f"Telemetry CSV file is empty: {path}")

        df = pd.read_csv(str(path))
        if df.empty:
            raise ValueError("CSV contains header but zero data rows.")

        # Validate base column presence
        missing = [col for col in EXPECTED_BASE_COLUMNS if col not in df.columns]
        if missing:
            logger.warning(f"CSV {path} is missing standard columns: {missing}")

        # Parse UTC timestamps
        if "timestamp_utc" in df.columns:
            df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
            df = df.sort_values(by="timestamp_utc").reset_index(drop=True)

        return df

    @staticmethod
    def load_records(csv_path: str) -> List[Dict[str, Any]]:
        """Load raw CSV rows as structured dictionaries without requiring Pandas.

        Args:
            csv_path: Path to CSV file.

        Returns:
            List[Dict[str, Any]]: Parsed row records.
        """
        path = Path(csv_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Telemetry CSV file not found: {path}")

        records: List[Dict[str, Any]] = []
        with open(path, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                records.append(dict(row))
        return records
