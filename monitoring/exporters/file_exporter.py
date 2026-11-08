"""GreenOps Monitoring Local File Telemetry Exporter.

Provides offline disk fallback buffering by persisting telemetry batches to
append-only JSON Lines (.jsonl) spool files, along with atomic file retrieval
and cleanup capabilities for backfilling when upstream connectivity is restored.
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import List, Optional

from monitoring.config.settings import settings
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.exporters.file")


class FileExporter(BaseExporter):
    """Local filesystem spool exporter for offline resiliency."""

    def __init__(self, export_dir: Optional[Path] = None) -> None:
        self.export_dir: Path = Path(export_dir or settings.fallback_export_dir)
        try:
            self.export_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error(
                "Failed to initialize fallback export directory %s: %s",
                self.export_dir,
                exc,
            )

    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        """Persist a batch of telemetry records to a timestamped JSON Lines file."""
        if not batch:
            return True

        timestamp_str = int(time.time())
        unique_suffix = uuid.uuid4().hex[:6]
        spool_file = self.export_dir / f"spool_{timestamp_str}_{unique_suffix}.jsonl"

        try:
            lines = [payload.to_json() + "\n" for payload in batch]
            spool_file.write_text("".join(lines), encoding="utf-8")
            logger.info(
                "Persisted fallback batch of %d records to %s",
                len(batch),
                spool_file.name,
            )
            return True
        except OSError as exc:
            logger.error(
                "Failed to write fallback telemetry batch to %s: %s",
                spool_file,
                exc,
            )
            return False

    def list_spool_files(self) -> List[Path]:
        """Return a sorted list of all pending spool files on disk."""
        if not self.export_dir.exists():
            return []
        return sorted(self.export_dir.glob("spool_*.jsonl"))

    def read_spool_file(self, file_path: Path) -> List[SystemTelemetryPayload]:
        """Read and parse telemetry payloads from a single spool file.

        Args:
            file_path: Absolute path to the targeted .jsonl spool file.

        Returns:
            List[SystemTelemetryPayload]: Payloads recovered from this specific file.
        """
        payloads: List[SystemTelemetryPayload] = []
        try:
            content = file_path.read_text(encoding="utf-8")
            for line in content.splitlines():
                cleaned = line.strip()
                if cleaned:
                    payloads.append(SystemTelemetryPayload.model_validate_json(cleaned))
        except Exception as exc:
            logger.warning("Failed to parse spool file %s; skipping: %s", file_path.name, exc)
        return payloads

    def delete_spool_file(self, file_path: Path) -> bool:
        """Atomically delete a specific spool file after confirmed transmission."""
        try:
            file_path.unlink(missing_ok=True)
            logger.debug("Cleaned up backfilled spool file %s", file_path.name)
            return True
        except OSError as exc:
            logger.warning("Failed to remove spool file %s: %s", file_path.name, exc)
            return False

    def read_spool(self, delete_after_read: bool = False) -> List[SystemTelemetryPayload]:
        """Legacy helper reading all spooled records across all files."""
        all_payloads: List[SystemTelemetryPayload] = []
        for file_path in self.list_spool_files():
            file_records = self.read_spool_file(file_path)
            all_payloads.extend(file_records)
            if delete_after_read:
                self.delete_spool_file(file_path)
        return all_payloads
