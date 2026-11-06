"""GreenOps Monitoring Local File Telemetry Exporter.

Provides offline disk fallback buffering by persisting telemetry batches to
append-only JSON Lines (.jsonl) spool files, along with retrieval capabilities
for backfilling when upstream connectivity is restored.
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

    def read_spool(
        self, delete_after_read: bool = False
    ) -> List[SystemTelemetryPayload]:
        recovered_payloads: List[SystemTelemetryPayload] = []

        if not self.export_dir.exists():
            return recovered_payloads

        spool_files = sorted(self.export_dir.glob("spool_*.jsonl"))

        for file_path in spool_files:
            try:
                content = file_path.read_text(encoding="utf-8")
                file_payloads: List[SystemTelemetryPayload] = []

                for line in content.splitlines():
                    cleaned_line = line.strip()
                    if cleaned_line:
                        payload = SystemTelemetryPayload.model_validate_json(
                            cleaned_line
                        )
                        file_payloads.append(payload)

                recovered_payloads.extend(file_payloads)

                if delete_after_read:
                    file_path.unlink(missing_ok=True)
                    logger.debug("Removed processed spool file %s", file_path.name)

            except Exception as exc:
                logger.warning(
                    "Error parsing spool file %s; skipping: %s",
                    file_path.name,
                    exc,
                )

        return recovered_payloads

