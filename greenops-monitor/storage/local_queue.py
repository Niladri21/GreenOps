"""GreenOps Monitor Durable Local Storage and Offline Recovery Queue.

Provides a robust, zero-maintenance SQLite persistent outbox operating in
Write-Ahead Logging (WAL) mode. Guarantees that every validated telemetry payload
is stored locally before network delivery and recovered safely after crashes or outages.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

logger = logging.getLogger("greenops.monitor.storage.local_queue")

_DEFAULT_DB_PATH: Path = Path("data") / "greenops_queue.db"


class QueueStatus(str, Enum):
    """Lifecycle statuses for outbox telemetry entries."""

    PENDING = "pending"
    INFLIGHT = "inflight"
    DELIVERED = "delivered"
    QUARANTINED = "quarantined"


class LocalQueue:
    """Durable SQLite transactional outbox for telemetry payload persistence and recovery."""

    def __init__(
        self,
        db_path: Union[str, Path] = _DEFAULT_DB_PATH,
        busy_timeout: float = 10.0,
        stale_threshold_seconds: float = 300.0,
    ) -> None:
        """Initialize LocalQueue with storage location and timeout parameters.

        Args:
            db_path: Filesystem path to SQLite queue database (default: data/greenops_queue.db).
            busy_timeout: Busy timeout in seconds waiting for database locks.
            stale_threshold_seconds: Inflight timeout before an unacknowledged sample is recovered.
        """
        self.db_path = Path(db_path)
        self.busy_timeout = max(1.0, float(busy_timeout))
        self.stale_threshold_seconds = max(1.0, float(stale_threshold_seconds))
        self._lock = threading.Lock()

        self.initialize_database()

    def _get_connection(self) -> sqlite3.Connection:
        """Create and configure a SQLite connection with timeout and row factory."""
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=self.busy_timeout,
            isolation_level=None,  # Explicit transaction management
        )
        conn.row_factory = sqlite3.Row
        return conn

    def initialize_database(self) -> None:
        """Create database file, configure pragmas (WAL mode), and establish outbox schema."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        with self._lock:
            with self._get_connection() as conn:
                # Pragmas for concurrent read/write resilience
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute(f"PRAGMA busy_timeout={int(self.busy_timeout * 1000)};")
                conn.execute("PRAGMA temp_store=MEMORY;")

                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telemetry_outbox (
                        sample_id TEXT PRIMARY KEY,
                        server_id TEXT NOT NULL,
                        timestamp TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        retry_count INTEGER NOT NULL DEFAULT 0,
                        last_attempt_at REAL,
                        next_attempt_at REAL,
                        created_at REAL NOT NULL,
                        delivered_at REAL,
                        last_error TEXT
                    );
                    """
                )
                # Schema migration: check for missing columns in pre-existing database files
                existing_cols = {
                    row["name"] for row in conn.execute("PRAGMA table_info(telemetry_outbox);").fetchall()
                }
                if "next_attempt_at" not in existing_cols:
                    conn.execute("ALTER TABLE telemetry_outbox ADD COLUMN next_attempt_at REAL;")
                if "delivered_at" not in existing_cols:
                    conn.execute("ALTER TABLE telemetry_outbox ADD COLUMN delivered_at REAL;")
                if "last_error" not in existing_cols:
                    conn.execute("ALTER TABLE telemetry_outbox ADD COLUMN last_error TEXT;")
                if "timestamp" not in existing_cols:
                    conn.execute("ALTER TABLE telemetry_outbox ADD COLUMN timestamp TEXT;")
                    if "timestamp_utc" in existing_cols:
                        conn.execute("UPDATE telemetry_outbox SET timestamp = timestamp_utc WHERE timestamp IS NULL;")

                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_outbox_status_next 
                    ON telemetry_outbox (status, next_attempt_at ASC, created_at ASC);
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_outbox_server_id 
                    ON telemetry_outbox (server_id);
                    """
                )
        logger.debug("LocalQueue database initialized at %s in WAL mode.", self.db_path)

    def _extract_sample_metadata(
        self, sample: Any
    ) -> Tuple[str, str, str, str]:
        """Extract sample_id, server_id, timestamp, and payload_json from a model or dict."""
        now_epoch = time.time()
        if hasattr(sample, "model_dump_json"):
            payload_json = sample.model_dump_json()
            sample_id = str(getattr(sample, "sample_id", None) or uuid.uuid4())
            server_id = str(getattr(sample, "server_id", "unknown-server"))
            ts = getattr(sample, "timestamp_utc", None) or getattr(sample, "timestamp", None)
            timestamp_str = ts.isoformat() if hasattr(ts, "isoformat") else str(ts or now_epoch)
        elif isinstance(sample, dict):
            payload_json = json.dumps(sample)
            sample_id = str(sample.get("sample_id") or uuid.uuid4())
            server_id = str(sample.get("server_id") or "unknown-server")
            timestamp_str = str(sample.get("timestamp_utc") or sample.get("timestamp") or now_epoch)
        elif isinstance(sample, str):
            payload_json = sample
            try:
                parsed = json.loads(sample)
                sample_id = str(parsed.get("sample_id") or uuid.uuid4())
                server_id = str(parsed.get("server_id") or "unknown-server")
                timestamp_str = str(parsed.get("timestamp_utc") or parsed.get("timestamp") or now_epoch)
            except Exception:
                sample_id = str(uuid.uuid4())
                server_id = "unknown-server"
                timestamp_str = str(now_epoch)
        else:
            raise ValueError(f"Unsupported sample type: {type(sample)}")

        return sample_id, server_id, timestamp_str, payload_json

    def save_sample(self, sample: Any) -> bool:
        """Save a single validated telemetry sample locally before transmission.

        Args:
            sample: TelemetryPayload model, dict, or JSON string.

        Returns:
            bool: True if sample was inserted; False if duplicate was rejected.
        """
        return self.save_batch([sample]) == 1

    def save_batch(self, samples: Sequence[Any]) -> int:
        """Persist a batch of telemetry samples in a single transactional write.

        Args:
            samples: Sequence of TelemetryPayload models, dicts, or JSON strings.

        Returns:
            int: Number of new records successfully inserted (excluding duplicates).
        """
        if not samples:
            return 0

        now = time.time()
        records_to_insert: List[tuple] = []

        for s in samples:
            try:
                sample_id, server_id, ts, payload_json = self._extract_sample_metadata(s)
                records_to_insert.append(
                    (
                        sample_id,
                        server_id,
                        ts,
                        payload_json,
                        QueueStatus.PENDING.value,
                        0,
                        now,
                        now,
                    )
                )
            except Exception as exc:
                logger.error("Failed to parse sample for queue persistence: %s", exc)

        if not records_to_insert:
            return 0

        with self._lock:
            with self._get_connection() as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                    cursor = conn.executemany(
                        """
                        INSERT OR IGNORE INTO telemetry_outbox 
                        (sample_id, server_id, timestamp, payload_json, status, retry_count, next_attempt_at, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        records_to_insert,
                    )
                    conn.execute("COMMIT;")
                    return cursor.rowcount
                except Exception as err:
                    conn.execute("ROLLBACK;")
                    logger.error("Transaction rollback during save_batch: %s", err)
                    raise

    def get_pending_samples(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve eligible pending samples ordered chronologically (FIFO).

        Args:
            limit: Maximum records to return.

        Returns:
            List[Dict[str, Any]]: List of outbox record dictionaries.
        """
        now = time.time()
        with self._lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT sample_id, server_id, timestamp, payload_json, status, 
                           retry_count, last_attempt_at, next_attempt_at, created_at, 
                           delivered_at, last_error
                    FROM telemetry_outbox
                    WHERE status = ? AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                    ORDER BY created_at ASC
                    LIMIT ?;
                    """,
                    (QueueStatus.PENDING.value, now, max(1, limit)),
                ).fetchall()
                return [dict(row) for row in rows]

    def mark_inflight(self, sample_ids: Sequence[str]) -> int:
        """Mark claimed samples as 'inflight' with timestamp of current delivery attempt.

        Args:
            sample_ids: Sample IDs currently being sent.

        Returns:
            int: Number of records transitioned to inflight.
        """
        if not sample_ids:
            return 0

        now = time.time()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                placeholders = ",".join("?" for _ in sample_ids)
                cursor = conn.execute(
                    f"""
                    UPDATE telemetry_outbox
                    SET status = ?, last_attempt_at = ?
                    WHERE sample_id IN ({placeholders}) AND status = ?;
                    """,
                    [QueueStatus.INFLIGHT.value, now, *sample_ids, QueueStatus.PENDING.value],
                )
                conn.execute("COMMIT;")
                return cursor.rowcount

    def mark_delivered(self, sample_ids: Sequence[str]) -> int:
        """Mark successfully sent samples as 'delivered' with completion timestamp.

        Args:
            sample_ids: Sample IDs confirmed delivered by backend.

        Returns:
            int: Number of records marked delivered.
        """
        if not sample_ids:
            return 0

        now = time.time()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                placeholders = ",".join("?" for _ in sample_ids)
                cursor = conn.execute(
                    f"""
                    UPDATE telemetry_outbox
                    SET status = ?, delivered_at = ?
                    WHERE sample_id IN ({placeholders});
                    """,
                    [QueueStatus.DELIVERED.value, now, *sample_ids],
                )
                conn.execute("COMMIT;")
                return cursor.rowcount

    def increment_retry(
        self,
        sample_id: str,
        error: Optional[str] = None,
        base_backoff_seconds: float = 5.0,
    ) -> int:
        """Increment retry counter and calculate next retry attempt using exponential backoff.

        Args:
            sample_id: ID of sample that failed transmission.
            error: Error message or reason.
            base_backoff_seconds: Base backoff time multiplied exponentially.

        Returns:
            int: 1 if updated, 0 otherwise.
        """
        now = time.time()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                # Fetch current retry_count
                row = conn.execute(
                    "SELECT retry_count FROM telemetry_outbox WHERE sample_id = ?;",
                    (sample_id,),
                ).fetchone()
                if not row:
                    conn.execute("ROLLBACK;")
                    return 0

                current_retries = int(row["retry_count"])
                next_retries = current_retries + 1
                backoff = base_backoff_seconds * (2 ** min(current_retries, 6))
                next_attempt = now + backoff

                conn.execute(
                    """
                    UPDATE telemetry_outbox
                    SET status = ?, retry_count = ?, last_attempt_at = ?, 
                        next_attempt_at = ?, last_error = ?
                    WHERE sample_id = ?;
                    """,
                    (QueueStatus.PENDING.value, next_retries, now, next_attempt, error, sample_id),
                )
                conn.execute("COMMIT;")
                return 1

    def quarantine_sample(self, sample_id: str, error_reason: str) -> bool:
        """Quarantine a malformed or rejected sample with the diagnostic reason.

        Records in quarantine are retained for inspection and not deleted.

        Args:
            sample_id: Sample ID to isolate.
            error_reason: Explanation of the validation or delivery rejection.

        Returns:
            bool: True if record was quarantined, False if not found.
        """
        now = time.time()
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                cursor = conn.execute(
                    """
                    UPDATE telemetry_outbox
                    SET status = ?, last_error = ?, last_attempt_at = ?
                    WHERE sample_id = ?;
                    """,
                    (QueueStatus.QUARANTINED.value, error_reason, now, sample_id),
                )
                conn.execute("COMMIT;")
                return cursor.rowcount > 0

    def recover_stale_inflight(self, stale_threshold_seconds: Optional[float] = None) -> int:
        """Recover samples locked in 'inflight' status due to unexpected application crashes.

        Args:
            stale_threshold_seconds: Threshold in seconds (defaults to self.stale_threshold_seconds).

        Returns:
            int: Number of recovered records reverted to 'pending'.
        """
        threshold = float(stale_threshold_seconds or self.stale_threshold_seconds)
        cutoff = time.time() - threshold

        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                cursor = conn.execute(
                    """
                    UPDATE telemetry_outbox
                    SET status = ?, last_error = 'Recovered after unhandled inflight timeout'
                    WHERE status = ? AND (last_attempt_at IS NULL OR last_attempt_at <= ?);
                    """,
                    (QueueStatus.PENDING.value, QueueStatus.INFLIGHT.value, cutoff),
                )
                conn.execute("COMMIT;")
                recovered = cursor.rowcount
                if recovered > 0:
                    logger.info("Recovered %d stale inflight telemetry records to pending.", recovered)
                return recovered

    def get_queue_statistics(self) -> Dict[str, int]:
        """Return counts of outbox records broken down by lifecycle status.

        Returns:
            Dict[str, int]: Dictionary with pending, inflight, delivered, quarantined, and total.
        """
        with self._lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT status, COUNT(*) as count FROM telemetry_outbox GROUP BY status;"
                ).fetchall()

                stats = {
                    QueueStatus.PENDING.value: 0,
                    QueueStatus.INFLIGHT.value: 0,
                    QueueStatus.DELIVERED.value: 0,
                    QueueStatus.QUARANTINED.value: 0,
                }
                total = 0
                for r in rows:
                    st = r["status"]
                    cnt = int(r["count"])
                    stats[st] = cnt
                    total += cnt

                stats["total"] = total
                return stats

    def cleanup_delivered_samples(self, retention_seconds: float = 86400.0) -> int:
        """Purge acknowledged records delivered older than the retention threshold.

        Never deletes pending or quarantined samples.

        Args:
            retention_seconds: Age in seconds beyond which delivered samples are purged.

        Returns:
            int: Number of purged delivered rows.
        """
        cutoff = time.time() - max(0.0, retention_seconds)
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                cursor = conn.execute(
                    """
                    DELETE FROM telemetry_outbox
                    WHERE status = ? AND delivered_at IS NOT NULL AND delivered_at <= ?;
                    """,
                    (QueueStatus.DELIVERED.value, cutoff),
                )
                conn.execute("COMMIT;")
                return cursor.rowcount

    def checkpoint_wal(self, mode: str = "PASSIVE") -> None:
        """Run an explicit SQLite WAL checkpoint pass to truncate -wal files.

        Args:
            mode: PRAGMA wal_checkpoint mode ('PASSIVE', 'FULL', 'RESTART', 'TRUNCATE').
        """
        valid_modes = {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}
        target_mode = mode.upper() if mode.upper() in valid_modes else "PASSIVE"
        with self._lock:
            with self._get_connection() as conn:
                try:
                    conn.execute(f"PRAGMA wal_checkpoint({target_mode});")
                except Exception as exc:
                    logger.debug("WAL checkpoint (%s) note: %s", target_mode, exc)

    # -------------------------------------------------------------------------
    # Backward Compatibility Adapter Methods for Existing Scheduler
    # -------------------------------------------------------------------------

    def enqueue(self, payload: Any) -> bool:
        """Backward-compatible enqueue delegating to save_sample."""
        return self.save_sample(payload)

    def claim_batch(self, limit: int = 50) -> List[Tuple[str, Any]]:
        """Backward-compatible batch claim: atomically marks pending items as inflight."""
        pending = self.get_pending_samples(limit=limit)
        if not pending:
            return []

        sample_ids = [p["sample_id"] for p in pending]
        self.mark_inflight(sample_ids)

        claimed: List[Tuple[str, Any]] = []
        for p in pending:
            claimed.append((p["sample_id"], p["payload_json"]))
        return claimed

    def acknowledge(self, sample_ids: Sequence[str]) -> int:
        """Backward-compatible acknowledge delegating to mark_delivered."""
        return self.mark_delivered(sample_ids)

    def rollback(self, sample_ids: Sequence[str]) -> int:
        """Backward-compatible rollback resetting inflight items back to pending."""
        count = 0
        for sid in sample_ids:
            count += self.increment_retry(sid, error="Scheduler batch transmission failed")
        return count

    def get_queue_depth(self) -> int:
        """Backward-compatible pending count lookup."""
        return self.get_queue_statistics()[QueueStatus.PENDING.value]

    def purge_all(self) -> int:
        """Purge all outbox records (used for test teardown)."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("BEGIN IMMEDIATE TRANSACTION;")
                cursor = conn.execute("DELETE FROM telemetry_outbox;")
                conn.execute("COMMIT;")
                return cursor.rowcount
