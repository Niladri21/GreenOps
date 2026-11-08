"""GreenOps Monitoring CSV Telemetry Exporter.

Appends flattened telemetry batches to local CSV files with automatic header
detection, serving as historical training datasets for downstream ML models.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import List, Optional

from monitoring.config.settings import _MONITORING_ROOT
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.exporters.csv")


class CSVExporter(BaseExporter):
    """Incremental CSV batch exporter for historical training and time-series logging."""

    def __init__(self, filepath: Optional[Path | str] = None) -> None:
        """Initialize CSVExporter and ensure target parent directory exists.

        Args:
            filepath: Destination CSV file path. Defaults to monitoring/data/historical_telemetry.csv.
        """
        self.filepath: Path = Path(filepath or (_MONITORING_ROOT / "data" / "historical_telemetry.csv"))
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("Failed to initialize directory for CSV export %s: %s", self.filepath.parent, exc)

    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        """Flatten and append a batch of telemetry records to the destination CSV.

        Automatically inspects if the file is new/empty and writes field headers
        on the first write.

        Args:
            batch: List of validated SystemTelemetryPayload instances.

        Returns:
            bool: True if rows were written successfully, False otherwise.
        """
        if not batch:
            return True

        flat_records = [payload.to_flat_dict() for payload in batch]
        fieldnames = list(flat_records[0].keys())

        try:
            file_exists = self.filepath.exists() and self.filepath.stat().st_size > 0

            with open(self.filepath, mode="a", newline="", encoding="utf-8") as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                if not file_exists:
                    writer.writeheader()
                writer.writerows(flat_records)

            logger.debug(
                "Appended %d flattened records to historical CSV %s",
                len(flat_records),
                self.filepath.name,
            )
            return True
        except Exception as exc:
            logger.error("Failed to append telemetry batch to CSV %s: %s", self.filepath, exc)
            return False

