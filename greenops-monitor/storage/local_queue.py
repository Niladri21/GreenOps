"""GreenOps Monitor Local SQLite Queue Module.

Delegates persistence and durable outbox operations to canonical SQLiteOutbox
in monitoring.storage.outbox.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Tuple, Union

from monitoring.storage.outbox import SQLiteOutbox

try:
    from core.models import TelemetryPayload
except ImportError:
    from greenops_monitor.core.models import TelemetryPayload  # type: ignore

logger = logging.getLogger("greenops.monitor.storage.local_queue")


class LocalQueue:
    """Durable SQLite transactional outbox for telemetry payload queuing.
    
    Acts as a compatibility layer delegating all WAL outbox operations to the
    canonical SQLiteOutbox implementation.
    """

    def __init__(
        self,
        db_path: Union[str, Path] = "data/greenops_queue.db",
        max_bytes: int = 100 * 1024 * 1024,  # 100 MB default max quota
    ) -> None:
        self._outbox = SQLiteOutbox(db_path=db_path, max_bytes=max_bytes)
        self.db_path = self._outbox.db_path
        self.max_bytes = self._outbox.max_bytes

    def _get_connection(self):
        """Provide direct connection access delegating to the canonical outbox."""
        return self._outbox._get_connection()

    def enqueue(self, payload: TelemetryPayload) -> bool:
        """Enqueue a telemetry payload into the durable queue.

        Args:
            payload: TelemetryPayload instance.

        Returns:
            bool: True if persisted successfully, False otherwise.
        """
        return self._outbox.enqueue(payload)

    def claim_batch(self, limit: int = 50) -> List[Tuple[int, TelemetryPayload]]:
        """Atomically claim a batch of pending records for transmission.

        Args:
            limit: Maximum items to claim.

        Returns:
            List[Tuple[int, TelemetryPayload]]: List of (record_id, payload).
        """
        records = self._outbox.claim_batch(limit=limit)
        results: List[Tuple[int, TelemetryPayload]] = []
        for r in records:
            if r.record_id is not None:
                try:
                    payload = TelemetryPayload.model_validate_json(r.payload_json)
                    results.append((r.record_id, payload))
                except Exception as parse_err:
                    logger.error("Failed to parse claimed record %s: %s", r.record_id, parse_err)
        return results

    def acknowledge(self, row_ids: List[int]) -> int:
        """Acknowledge successful transmission by purging rows from queue.

        Args:
            row_ids: Primary key IDs of confirmed payloads.

        Returns:
            int: Number of deleted rows.
        """
        return self._outbox.acknowledge_ids(row_ids)

    def rollback(self, row_ids: List[int]) -> int:
        """Rollback claimed items back to 'pending' and increment retry counters.

        Args:
            row_ids: IDs of items that failed to transmit.

        Returns:
            int: Number of reverted rows.
        """
        return self._outbox.rollback_ids(row_ids)

    def get_queue_depth(self) -> int:
        """Return total count of non-acknowledged messages currently in queue."""
        return self._outbox.get_total_count()

    def purge_all(self) -> int:
        """Purge all records from the queue."""
        return self._outbox.purge_all()

    def checkpoint_wal(self, mode: str = "PASSIVE") -> Tuple[int, int, int]:
        """Execute periodic PRAGMA wal_checkpoint to compact WAL logs on flash storage."""
        return self._outbox.checkpoint_wal(mode)

    def close(self) -> None:
        """Checkpoint and close outbox."""
        self._outbox.close()
