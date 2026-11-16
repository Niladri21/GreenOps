"""GreenOps Monitor CSV Export Module."""

from __future__ import annotations

import csv
import logging
import threading
from pathlib import Path
from typing import List

try:
    from core.models import TelemetryPayload
except ImportError:
    from greenops_monitor.core.models import TelemetryPayload  # type: ignore

logger = logging.getLogger("greenops.monitor.storage.csv_export")


class CSVExporter:
    """Thread-safe exporter appending flattened telemetry records to historical CSV datasets."""

    def __init__(self, export_path: str = "data/exports/historical_telemetry.csv") -> None:
        self.export_path = Path(export_path).resolve()
        self.export_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, payload: TelemetryPayload) -> bool:
        """Append a single telemetry payload to the historical CSV.

        Args:
            payload: TelemetryPayload instance.

        Returns:
            bool: True if appended successfully.
        """
        return self.export_batch([payload]) == 1

    def export_batch(self, payloads: List[TelemetryPayload]) -> int:
        """Append multiple telemetry payloads in a single disk I/O transaction.

        Args:
            payloads: Collection of TelemetryPayload objects.

        Returns:
            int: Number of rows successfully written.
        """
        if not payloads:
            return 0

        rows = [p.to_flat_dict() for p in payloads]
        fieldnames = list(rows[0].keys())

        with self._lock:
            try:
                write_header = not self.export_path.exists() or self.export_path.stat().st_size == 0
                with open(self.export_path, mode="a", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    if write_header:
                        writer.writeheader()
                    writer.writerows(rows)
                return len(rows)
            except Exception as exc:
                logger.error(f"Failed to export batch to CSV ({self.export_path}): {exc}", exc_info=True)
                return 0
