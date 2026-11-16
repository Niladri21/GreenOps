"""GreenOps Monitoring SQLite Durable Outbox Storage.

Provides an embedded, zero-maintenance, resilient SQLite outbox database operating
in Write-Ahead Logging (WAL) mode. Ensures that telemetry generated during network
outages or central backend downtime is persisted locally and drained in strict
chronological FIFO order once connectivity resumes.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("greenops.monitoring.storage.outbox")

_DEFAULT_STORAGE_ROOT: Path = Path(__file__).resolve().parent.parent / "data"


class OutboxStatus(str, Enum):
    """Lifecycle state of records in the local outbox."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    ACKNOWLEDGED = "ACKNOWLEDGED"


class OutboxRecord(BaseModel):
    """Structured model representing an individual persisted outbox telemetry entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: Optional[int] = Field(default=None, description="Auto-incremented local primary key.")
    sample_id: str = Field(..., min_length=1, description="Unique UUIDv4 telemetry sample identifier.")
    server_id: str = Field(..., min_length=1, description="Unique host server identifier.")
    timestamp_utc: str = Field(..., min_length=1, description="ISO-8601 UTC timestamp of sample.")
    payload_json: str = Field(..., min_length=1, description="Serialized telemetry payload JSON.")
    retry_count: int = Field(default=0, ge=0, description="Number of delivery attempts made.")
    status: OutboxStatus = Field(default=OutboxStatus.PENDING, description="Current queue status.")
    created_at: float = Field(..., description="Monotonic or epoch timestamp when record was created.")
    last_attempt_at: Optional[float] = Field(default=None, description="Timestamp of most recent delivery attempt.")

    def to_payload_dict(self) -> Dict[str, Any]:
        """Deserialize payload_json into a Python dictionary."""
        return json.loads(self.payload_json)


class SQLiteOutbox:
    """Thread-safe SQLite persistent outbox manager in WAL mode."""

    def __init__(
        self,
        db_path: Optional[Union[str, Path]] = None,
        max_bytes: int = 536870912,  # 512 MB default ceiling
        retention_days: int = 30,
        busy_timeout: float = 10.0,
    ) -> None:
        """Initialize SQLite outbox with schema and journal configuration.

        Args:
            db_path: Optional filesystem path to outbox SQLite database.
            max_bytes: Maximum byte storage limit for the database file.
            retention_days: Maximum retention period in days for unacknowledged records.
            busy_timeout: Maximum seconds to wait for database locks before raising error.
        """
        if db_path is None:
            _DEFAULT_STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
            self.db_path = _DEFAULT_STORAGE_ROOT / "outbox.db"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.max_bytes: int = max(1024, max_bytes)  # Minimum 1KB
        self.retention_days: int = max(1, retention_days)
        self.busy_timeout: float = max(1.0, busy_timeout)
        self._lock: threading.Lock = threading.Lock()

        self._initialize_schema()

    def _get_connection(self) -> sqlite3.Connection:
        """Create and configure a SQLite connection with timeout and row factory."""
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=self.busy_timeout,
            isolation_level=None,  # Autocommit mode; transactions managed explicitly
        )
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize_schema(self) -> None:
        """Configure SQLite pragmas (WAL mode) and create the outbox table."""
        with self._lock:
            with self._get_connection() as conn:
                # Enable Write-Ahead Logging for high concurrency and performance
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute("PRAGMA temp_store=MEMORY;")

                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telemetry_outbox (
                        record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sample_id TEXT NOT NULL UNIQUE,
                        server_id TEXT NOT NULL,
                        timestamp_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        retry_count INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL DEFAULT 'PENDING',
                        created_at REAL NOT NULL,
                        last_attempt_at REAL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_outbox_status_created 
                    ON telemetry_outbox (status, created_at ASC);
                    """
                )
        logger.debug("SQLite outbox initialized in WAL mode at %s", self.db_path)

    def enqueue(self, payload: Any) -> bool:
        """Enqueue a single telemetry payload into the outbox.

        Args:
            payload: Pydantic payload model or dictionary with sample_id and server_id.

        Returns:
            bool: True if record was successfully persisted, False otherwise.
        """
        return self.enqueue_batch([payload]) == 1

    def enqueue_batch(self, payloads: Sequence[Any]) -> int:
        """Persist a batch of telemetry payloads in a single transaction.

        Args:
            payloads: Sequence of telemetry payloads or dictionaries.

        Returns:
            int: Number of payloads successfully enqueued.
        """
        if not payloads:
            return 0

        now = time.time()
        records_to_insert: List[tuple] = []

        for p in payloads:
            try:
                if hasattr(p, "model_dump_json"):
                    payload_json = p.model_dump_json()
                    sample_id = getattr(p, "sample_id", None) or getattr(p, "id", None)
                    server_id = getattr(p, "server_id", None) or getattr(p, "resource_id", "unknown")
                    ts = getattr(p, "timestamp_utc", None) or getattr(p, "timestamp", None)
                    timestamp_utc = ts.isoformat() if hasattr(ts, "isoformat") else str(ts or now)
                elif isinstance(p, dict):
                    payload_json = json.dumps(p)
                    sample_id = p.get("sample_id") or p.get("id")
                    server_id = p.get("server_id") or p.get("resource_id", "unknown")
                    timestamp_utc = str(p.get("timestamp_utc") or p.get("timestamp") or now)
                else:
                    logger.warning("Unsupported payload type for outbox enqueuing: %s", type(p))
                    continue

                if not sample_id:
                    import uuid
                    sample_id = str(uuid.uuid4())

                records_to_insert.append(
                    (sample_id, server_id, timestamp_utc, payload_json, OutboxStatus.PENDING.value, now)
                )
            except Exception as ser_err:
                logger.error("Failed to serialize payload for outbox insertion: %s", ser_err)

        if not records_to_insert:
            return 0

        inserted_count = 0
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    cursor = conn.executemany(
                        """
                        INSERT OR IGNORE INTO telemetry_outbox 
                        (sample_id, server_id, timestamp_utc, payload_json, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        records_to_insert,
                    )
                    conn.execute("COMMIT;")
                    inserted_count = cursor.rowcount
            except Exception as exc:
                logger.error("Failed to commit outbox batch insertion: %s", exc, exc_info=True)

        self._check_and_enforce_storage_quota()
        return inserted_count

    def claim_batch(self, limit: int = 50) -> List[OutboxRecord]:
        """Claim up to `limit` pending records for transmission, transitioning them to PROCESSING.

        Args:
            limit: Maximum count of pending records to claim.

        Returns:
            List[OutboxRecord]: Claimed records ordered chronologically by created_at.
        """
        claimed: List[OutboxRecord] = []
        now = time.time()

        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    cursor = conn.execute(
                        """
                        SELECT record_id, sample_id, server_id, timestamp_utc, payload_json, 
                               retry_count, status, created_at, last_attempt_at
                        FROM telemetry_outbox
                        WHERE status = 'PENDING'
                        ORDER BY created_at ASC
                        LIMIT ?;
                        """,
                        (max(1, limit),),
                    )
                    rows = cursor.fetchall()

                    if rows:
                        record_ids = [r["record_id"] for r in rows]
                        placeholders = ",".join("?" for _ in record_ids)
                        conn.execute(
                            f"""
                            UPDATE telemetry_outbox
                            SET status = 'PROCESSING', last_attempt_at = ?
                            WHERE record_id IN ({placeholders});
                            """,
                            [now] + record_ids,
                        )

                        for r in rows:
                            claimed.append(
                                OutboxRecord(
                                    record_id=r["record_id"],
                                    sample_id=r["sample_id"],
                                    server_id=r["server_id"],
                                    timestamp_utc=r["timestamp_utc"],
                                    payload_json=r["payload_json"],
                                    retry_count=r["retry_count"],
                                    status=OutboxStatus.PROCESSING,
                                    created_at=r["created_at"],
                                    last_attempt_at=now,
                                )
                            )
                    conn.execute("COMMIT;")
            except Exception as exc:
                logger.error("Failed to claim outbox batch: %s", exc, exc_info=True)

        return claimed

    def acknowledge_batch(self, sample_ids: Sequence[str]) -> int:
        """Acknowledge successful transmission, permanently removing the records from the outbox.

        Args:
            sample_ids: Sequence of successfully delivered sample identifiers.

        Returns:
            int: Number of records purged.
        """
        if not sample_ids:
            return 0

        purged_count = 0
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    placeholders = ",".join("?" for _ in sample_ids)
                    cursor = conn.execute(
                        f"""
                        DELETE FROM telemetry_outbox
                        WHERE sample_id IN ({placeholders});
                        """,
                        list(sample_ids),
                    )
                    conn.execute("COMMIT;")
                    purged_count = cursor.rowcount
            except Exception as exc:
                logger.error("Failed to acknowledge outbox batch: %s", exc, exc_info=True)

        return purged_count

    def rollback_batch(self, sample_ids: Sequence[str]) -> int:
        """Roll back failed transmission attempts, returning records to PENDING status with incremented retry count.

        Args:
            sample_ids: Sequence of sample identifiers that failed delivery.

        Returns:
            int: Number of records reverted to PENDING.
        """
        if not sample_ids:
            return 0

        rolled_back_count = 0
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    placeholders = ",".join("?" for _ in sample_ids)
                    cursor = conn.execute(
                        f"""
                        UPDATE telemetry_outbox
                        SET status = 'PENDING', retry_count = retry_count + 1
                        WHERE sample_id IN ({placeholders});
                        """,
                        list(sample_ids),
                    )
                    conn.execute("COMMIT;")
                    rolled_back_count = cursor.rowcount
            except Exception as exc:
                logger.error("Failed to roll back outbox batch: %s", exc, exc_info=True)

        return rolled_back_count

    def acknowledge_ids(self, record_ids: Sequence[int]) -> int:
        """Acknowledge successful transmission by record_id, purging records.

        Args:
            record_ids: Sequence of primary key IDs of delivered records.

        Returns:
            int: Number of records purged.
        """
        if not record_ids:
            return 0

        purged_count = 0
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    placeholders = ",".join("?" for _ in record_ids)
                    cursor = conn.execute(
                        f"""
                        DELETE FROM telemetry_outbox
                        WHERE record_id IN ({placeholders});
                        """,
                        list(record_ids),
                    )
                    conn.execute("COMMIT;")
                    purged_count = cursor.rowcount
            except Exception as exc:
                logger.error("Failed to acknowledge outbox record IDs: %s", exc, exc_info=True)

        return purged_count

    def rollback_ids(self, record_ids: Sequence[int]) -> int:
        """Roll back failed records by record_id, reverting to PENDING and incrementing retry count.

        Args:
            record_ids: Sequence of primary key IDs that failed delivery.

        Returns:
            int: Number of records reverted.
        """
        if not record_ids:
            return 0

        rolled_back_count = 0
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    placeholders = ",".join("?" for _ in record_ids)
                    cursor = conn.execute(
                        f"""
                        UPDATE telemetry_outbox
                        SET status = 'PENDING', retry_count = retry_count + 1
                        WHERE record_id IN ({placeholders});
                        """,
                        list(record_ids),
                    )
                    conn.execute("COMMIT;")
                    rolled_back_count = cursor.rowcount
            except Exception as exc:
                logger.error("Failed to roll back outbox record IDs: %s", exc, exc_info=True)

        return rolled_back_count

    def purge_all(self) -> int:
        """Purge all records from the outbox."""
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    cursor = conn.execute("DELETE FROM telemetry_outbox;")
                    conn.execute("COMMIT;")
                    return cursor.rowcount
            except Exception as exc:
                logger.error("Failed to purge all outbox records: %s", exc)
                return 0

    def get_pending_count(self) -> int:
        """Return the current number of PENDING records in the outbox."""
        with self._lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.execute("SELECT COUNT(*) as cnt FROM telemetry_outbox WHERE status = 'PENDING';")
                    row = cursor.fetchone()
                    return int(row["cnt"]) if row else 0
            except Exception as exc:
                logger.error("Failed to query outbox pending count: %s", exc)
                return 0

    def get_total_count(self) -> int:
        """Return the total number of records (PENDING + PROCESSING) in the outbox."""
        with self._lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.execute("SELECT COUNT(*) as cnt FROM telemetry_outbox;")
                    row = cursor.fetchone()
                    return int(row["cnt"]) if row else 0
            except Exception as exc:
                logger.error("Failed to query outbox total count: %s", exc)
                return 0

    def _check_and_enforce_storage_quota(self) -> None:
        """Enforce maximum database byte limit and time-based retention policy."""
        try:
            if not self.db_path.exists():
                return

            total_size = 0
            if self.db_path.exists():
                total_size += self.db_path.stat().st_size

            wal_path = self.db_path.with_name(f"{self.db_path.name}-wal")
            if wal_path.exists():
                total_size += wal_path.stat().st_size

            if total_size <= self.max_bytes:
                return

            logger.warning(
                "SQLite outbox size (%d bytes) exceeds quota (%d bytes). Performing FIFO eviction.",
                total_size,
                self.max_bytes,
            )

            with self._lock:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    # Evict the oldest 20% of records
                    conn.execute(
                        """
                        DELETE FROM telemetry_outbox
                        WHERE record_id IN (
                            SELECT record_id FROM telemetry_outbox
                            ORDER BY created_at ASC
                            LIMIT (SELECT MAX(10, COUNT(*) / 5) FROM telemetry_outbox)
                        );
                        """
                    )
                    conn.execute("COMMIT;")
        except Exception as exc:
            logger.error("Failed to enforce outbox storage quota: %s", exc)

    def purge_expired_records(self) -> int:
        """Purge records older than configured retention_days."""
        cutoff = time.time() - (self.retention_days * 86400.0)
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    cursor = conn.execute(
                        "DELETE FROM telemetry_outbox WHERE created_at < ?;",
                        (cutoff,),
                    )
                    conn.execute("COMMIT;")
                    return cursor.rowcount
            except Exception as exc:
                logger.error("Failed to purge expired outbox records: %s", exc)
                return 0

    def checkpoint_wal(self, mode: str = "PASSIVE") -> Tuple[int, int, int]:
        """Execute periodic PRAGMA wal_checkpoint to keep WAL files compact on embedded flash storage.

        Modes:
            - PASSIVE: Checkpoints as many frames as possible without blocking concurrent operations.
            - FULL: Checkpoints all frames, blocking if necessary until active operations conclude.
            - RESTART: Like FULL, and restarts the log file frame numbering.
            - TRUNCATE: Like RESTART, and truncates the -wal file to 0 bytes.

        Returns:
            Tuple[int, int, int]: (busy_flag, log_frames, checkpointed_frames).
        """
        valid_modes = {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}
        target_mode = mode.upper() if mode.upper() in valid_modes else "PASSIVE"

        with self._lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.execute(f"PRAGMA wal_checkpoint({target_mode});")
                    row = cursor.fetchone()
                    if row:
                        busy, log_frames, checkpointed = int(row[0]), int(row[1]), int(row[2])
                        logger.debug(
                            "SQLite outbox WAL checkpoint (%s): busy=%d, log_frames=%d, checkpointed=%d",
                            target_mode,
                            busy,
                            log_frames,
                            checkpointed,
                        )
                        return (busy, log_frames, checkpointed)
            except Exception as exc:
                logger.warning("Failed to execute SQLite WAL checkpoint (%s): %s", target_mode, exc)
        return (1, 0, 0)

    def close(self) -> None:
        """Execute checkpoint and optimize SQLite database on shutdown."""
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    conn.execute("PRAGMA optimize;")
                logger.debug("SQLite outbox WAL checkpoint completed successfully.")
            except Exception as exc:
                logger.debug("Outbox close checkpoint: %s", exc)
