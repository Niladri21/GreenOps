"""GreenOps Monitoring CSV Telemetry Exporter.

Appends flattened telemetry batches to local CSV files with an immutable canonical schema,
strict None-value handling, RFC-compliant escaping, and robust write error containment.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from monitoring.config.settings import settings
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.exporters.csv")


class CSVExporter(BaseExporter):
    """Incremental CSV batch exporter for historical training and time-series logging."""

    # Canonical 34-column schema matching SystemTelemetryPayload.to_flat_dict()
    CANONICAL_FIELDNAMES: Sequence[str] = (
        "server_id",
        "timestamp_utc",
        # CPU Metrics
        "cpu_usage_percent",
        "cpu_logical_cores",
        "cpu_physical_cores",
        "cpu_frequency_mhz",
        "cpu_context_switches",
        "cpu_interrupts",
        # Memory Metrics
        "memory_total_bytes",
        "memory_available_bytes",
        "memory_used_bytes",
        "memory_usage_percent",
        "memory_swap_total_bytes",
        "memory_swap_used_bytes",
        "memory_swap_percent",
        # Disk Metrics
        "disk_mount_point",
        "disk_total_bytes",
        "disk_used_bytes",
        "disk_free_bytes",
        "disk_usage_percent",
        "disk_read_bytes",
        "disk_write_bytes",
        "disk_read_count",
        "disk_write_count",
        # Network Metrics
        "network_bytes_sent",
        "network_bytes_recv",
        "network_tx_throughput_bps",
        "network_rx_throughput_bps",
        "network_packets_sent",
        "network_packets_recv",
        "network_err_in",
        "network_err_out",
        "network_drop_in",
        "network_drop_out",
    )

    def __init__(self, filepath: Optional[Path | str] = None) -> None:
        """Initialize CSVExporter and ensure target parent directory exists.

        Args:
            filepath: Destination CSV file path. Defaults to settings.csv_export_file_path.
        """
        self.filepath: Path = Path(filepath or settings.csv_export_file_path)
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error(
                "Failed to initialize directory for CSV export %s: %s",
                self.filepath.parent,
                exc,
            )

    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        """Flatten and append a batch of telemetry records to the destination CSV.

        Guarantees:
        - Consistent 34-column schema across all writes.
        - Automatic header generation on empty/new file.
        - Safe escaping for strings containing quotes, commas, and backslashes.
        - Missing/None metrics written as clean empty fields (no synthetic fabrication).
        - Atomic context management; returns False on I/O error to prevent buffer loss.

        Args:
            batch: List of validated SystemTelemetryPayload instances.

        Returns:
            bool: True if rows were written successfully, False otherwise.
        """
        if not batch:
            return True

        # Flatten records and ensure None is represented as empty string ""
        formatted_rows: List[Dict[str, Any]] = []
        for payload in batch:
            flat = payload.to_flat_dict()
            sanitized: Dict[str, Any] = {}
            for key in self.CANONICAL_FIELDNAMES:
                val = flat.get(key)
                sanitized[key] = "" if val is None else val
            formatted_rows.append(sanitized)

        try:
            # Re-ensure parent directory exists in case it was purged at runtime
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            file_exists = self.filepath.exists() and self.filepath.stat().st_size > 0

            with open(
                self.filepath,
                mode="a",
                newline="",
                encoding="utf-8",
            ) as csvfile:
                writer = csv.DictWriter(
                    csvfile,
                    fieldnames=list(self.CANONICAL_FIELDNAMES),
                    restval="",
                    extrasaction="ignore",
                    quoting=csv.QUOTE_MINIMAL,
                )

                if not file_exists:
                    writer.writeheader()

                writer.writerows(formatted_rows)
                csvfile.flush()

            logger.info(
                "Successfully exported %d telemetry records to %s",
                len(batch),
                self.filepath,
            )
            return True

        except Exception as exc:
            logger.error(
                "Failed to append telemetry batch to CSV %s: %s",
                self.filepath,
                exc,
                exc_info=True,
            )
            return False
