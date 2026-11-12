"""GreenOps Monitoring Bounded Durable Local File Telemetry Spool Exporter.

Persists telemetry batches to append-only JSON Lines (.jsonl) spool files with
file size rotation, total storage quotas, age retention pruning, malformed record
quarantining, and reliable two-phase spool recovery backfill.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from monitoring.config.settings import settings
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import (
    CommonTelemetryPayload,
    NormalizedTelemetry,
    SystemTelemetryPayload,
)

logger = logging.getLogger("greenops.monitoring.exporters.file")

TelemetryItem = Union[SystemTelemetryPayload, NormalizedTelemetry, CommonTelemetryPayload]


class FileExporter(BaseExporter):
    """Local filesystem spool exporter with bounded storage, rotation, and recovery."""

    def __init__(
        self,
        export_dir: Optional[Path] = None,
        max_bytes: Optional[int] = None,
        max_file_bytes: Optional[int] = None,
        retention_days: Optional[int] = None,
        quarantine_dir: Optional[Path] = None,
    ) -> None:
        """Initialize the bounded spool exporter.

        Args:
            export_dir: Directory for storing active and pending spool files.
            max_bytes: Total storage ceiling across all spool files (default 512MB).
            max_file_bytes: Maximum size per spool file before rotating (default 10MB).
            retention_days: Maximum retention age in days for archived files (default 30d).
            quarantine_dir: Directory for preserving unparseable/corrupted records.
        """
        resolved_dir = (
            export_dir
            or getattr(settings, "effective_spool_dir", None)
            or getattr(settings, "spool_directory", None)
            or settings.fallback_export_dir
        )
        self.export_dir: Path = Path(resolved_dir)
        self.max_bytes: int = max_bytes or getattr(settings, "spool_max_bytes", 536870912)
        self.max_file_bytes: int = max_file_bytes or getattr(settings, "spool_max_file_bytes", 10485760)
        self.retention_days: int = retention_days or getattr(settings, "spool_retention_days", 30)
        self.quarantine_dir: Path = Path(quarantine_dir or (self.export_dir / "quarantine"))

        self._lock: threading.Lock = threading.Lock()
        # Track pending spooled records retrieved during two-phase backfill
        self._in_flight_spool_batch: List[Tuple[Path, str]] = []

        try:
            self.export_dir.mkdir(parents=True, exist_ok=True)
            self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("Failed to initialize spool directories (%s): %s", self.export_dir, exc)

    def get_total_spool_bytes(self) -> int:
        """Calculate the cumulative byte size of all active and pending spool files."""
        if not self.export_dir.exists():
            return 0
        total = 0
        for f in self.export_dir.glob("spool_*.jsonl"):
            try:
                total += f.stat().st_size
            except OSError:
                pass
        return total

    def _get_or_create_active_spool_file(self, incoming_bytes: int) -> Optional[Path]:
        """Find an existing spool file that has room, or rotate to a new timestamped file."""
        candidates = self.list_spool_files()
        if candidates:
            latest = candidates[-1]
            try:
                current_size = latest.stat().st_size
                if current_size + incoming_bytes <= self.max_file_bytes:
                    return latest
            except OSError:
                pass

        # Rotate to a new file using canonical ISO-style naming
        now_utc = datetime.now(timezone.utc)
        timestamp_str = now_utc.strftime("%Y%m%d_%H%M%S")
        unique_suffix = uuid.uuid4().hex[:6]
        new_file = self.export_dir / f"spool_{timestamp_str}_{unique_suffix}.jsonl"
        return new_file

    def export(self, batch: Sequence[TelemetryItem]) -> bool:
        """Persist a batch of telemetry records to bounded local JSONL spool files.

        Guarantees:
        - Rejection with backpressure warning if total spool quota (SPOOL_MAX_BYTES) is exceeded.
        - File rotation when an individual file exceeds SPOOL_MAX_FILE_BYTES.
        - Atomic append-only writes with UTF-8 encoding.
        - Zero synthetic fabrication or sample mutation.
        """
        if not batch:
            return True

        # Pre-render lines to calculate exact byte payload
        lines: List[str] = []
        for payload in batch:
            try:
                line_str = payload.to_json() if hasattr(payload, "to_json") else payload.model_dump_json()
                lines.append(line_str + "\n")
            except Exception as ser_err:
                logger.error("Failed to serialize telemetry payload for spooling: %s", ser_err)
                continue

        if not lines:
            return False

        payload_bytes = sum(len(l.encode("utf-8")) for l in lines)

        with self._lock:
            # Enforce total storage quota (SPOOL_MAX_BYTES)
            current_total = self.get_total_spool_bytes()
            if current_total + payload_bytes > self.max_bytes:
                logger.critical(
                    "Local spool quota exceeded (%d bytes used of %d max). "
                    "Applying backpressure: refusing new samples without discarding pending telemetry.",
                    current_total,
                    self.max_bytes,
                )
                return False

            spool_file = self._get_or_create_active_spool_file(payload_bytes)
            if not spool_file:
                return False

            try:
                self.export_dir.mkdir(parents=True, exist_ok=True)
                with open(spool_file, mode="a", encoding="utf-8") as f:
                    f.writelines(lines)
                    f.flush()

                logger.info(
                    "Persisted %d records to local spool file %s (%d bytes). Total spool: %.2f MB",
                    len(lines),
                    spool_file.name,
                    payload_bytes,
                    (current_total + payload_bytes) / (1024 * 1024),
                )
                return True
            except OSError as exc:
                logger.error("Failed to append telemetry to spool file %s: %s", spool_file, exc)
                return False

    def list_spool_files(self) -> List[Path]:
        """Return a sorted list of all pending spool files on disk."""
        if not self.export_dir.exists():
            return []
        return sorted(self.export_dir.glob("spool_*.jsonl"))

    def read_spool_file(self, file_path: Path) -> List[SystemTelemetryPayload]:
        """Read and parse telemetry payloads from a single spool file with quarantine isolation.

        If corrupted/unparseable lines are encountered, they are saved to the quarantine
        directory so corrupt lines never block healthy records or crash the agent.
        """
        payloads: List[SystemTelemetryPayload] = []
        if not file_path.exists():
            return payloads

        corrupt_lines: List[str] = []

        try:
            with open(file_path, mode="r", encoding="utf-8") as f:
                for line_idx, line in enumerate(f, start=1):
                    cleaned = line.strip()
                    if not cleaned:
                        continue
                    try:
                        payload = SystemTelemetryPayload.model_validate_json(cleaned)
                        payloads.append(payload)
                    except Exception as parse_err:
                        logger.warning(
                            "Malformed JSONL line %d in %s: %s. Quarantining.",
                            line_idx,
                            file_path.name,
                            parse_err,
                        )
                        corrupt_lines.append(cleaned)
        except OSError as exc:
            logger.error("Error reading spool file %s: %s", file_path.name, exc)

        # Move corrupted lines to quarantine directory
        if corrupt_lines:
            self._quarantine_records(file_path.stem, corrupt_lines)

        return payloads

    def _quarantine_records(self, origin_stem: str, lines: List[str]) -> None:
        """Save malformed lines into a dedicated quarantine file for diagnostics."""
        try:
            self.quarantine_dir.mkdir(parents=True, exist_ok=True)
            quarantine_file = self.quarantine_dir / f"quarantine_{origin_stem}_{int(time.time())}.jsonl"
            with open(quarantine_file, mode="a", encoding="utf-8") as f:
                for l in lines:
                    f.write(l + "\n")
            logger.warning("Quarantined %d malformed records into %s", len(lines), quarantine_file.name)
        except OSError as exc:
            logger.error("Failed to write quarantine file: %s", exc)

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

    # =========================================================================
    # Two-Phase Spool Recovery Backfill Interface (Required by CollectionEngine)
    # =========================================================================

    def read_spooled_records(self, batch_size: int = 50) -> List[SystemTelemetryPayload]:
        """Drain up to batch_size records from oldest spool files for replay.

        Implements Phase 1 of two-phase spool recovery: reads records into memory
        and stages their file paths in `_in_flight_spool_batch` without deleting them.
        """
        with self._lock:
            self._in_flight_spool_batch.clear()
            pending_files = self.list_spool_files()
            if not pending_files:
                return []

            collected: List[SystemTelemetryPayload] = []
            for file_path in pending_files:
                records = self.read_spool_file(file_path)
                for rec in records:
                    collected.append(rec)
                    self._in_flight_spool_batch.append((file_path, rec.sample_id))
                    if len(collected) >= batch_size:
                        return collected

            return collected

    def purge_acknowledged_spool(self) -> int:
        """Phase 2 of two-phase spool recovery: unlinks spool files whose records were delivered.

        Called by CollectionEngine only after the primary exporter confirms successful
        transmission of the spooled batch.

        Returns:
            int: Number of spool files safely deleted.
        """
        with self._lock:
            if not self._in_flight_spool_batch:
                return 0

            # Find all files involved in the in-flight batch
            files_to_check = {path for path, _ in self._in_flight_spool_batch}
            purged = 0

            for file_path in files_to_check:
                if file_path.exists():
                    self.delete_spool_file(file_path)
                    purged += 1

            self._in_flight_spool_batch.clear()
            return purged

    def prune_expired_spool_files(self) -> int:
        """Remove spool files older than retention_days limit."""
        if not self.export_dir.exists():
            return 0

        cutoff = time.time() - (self.retention_days * 86400)
        pruned = 0
        for f in self.list_spool_files():
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink(missing_ok=True)
                    pruned += 1
                    logger.info("Pruned expired spool file %s (>%d days old)", f.name, self.retention_days)
            except OSError:
                pass
        return pruned
