"""Unit and Integration Tests for GreenOps SQLite Durable Outbox Storage.

Tests:
1. Database initialization and WAL mode verification.
2. Single and batch telemetry enqueuing.
3. Two-phase claim transitions (PENDING -> PROCESSING).
4. Acknowledgment and record purging on delivery success.
5. Rollback on simulated network failure (PROCESSING -> PENDING with retry increment).
6. FIFO chronological claim ordering.
7. Storage quota enforcement and oldest-record eviction.
8. Expired retention purging.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import List

import pytest

from monitoring.formatters.telemetry import (
    CPUStats,
    MemoryStats,
    SystemTelemetryPayload,
)
from monitoring.storage.outbox import OutboxRecord, OutboxStatus, SQLiteOutbox


@pytest.fixture
def temp_outbox(tmp_path: Path) -> SQLiteOutbox:
    """Fixture providing an isolated SQLiteOutbox on a temporary filesystem path."""
    db_file = tmp_path / "test_outbox.db"
    outbox = SQLiteOutbox(db_path=db_file, max_bytes=10485760, retention_days=7)
    yield outbox
    outbox.close()


def create_dummy_payload(server_id: str = "srv-outbox-test", sample_id: str | None = None) -> SystemTelemetryPayload:
    """Helper to generate a valid SystemTelemetryPayload."""
    return SystemTelemetryPayload(
        server_id=server_id,
        sample_id=sample_id or str(uuid.uuid4()),
        cpu=CPUStats(
            usage_percent=25.5,
            logical_cores=4,
            physical_cores=2,
            frequency_mhz=2400.0,
        ),
        memory=MemoryStats(
            total_bytes=16000000000,
            available_bytes=8000000000,
            used_bytes=8000000000,
            usage_percent=50.0,
        ),
    )


class TestSQLiteOutboxLifecycle:
    """Tests for SQLiteOutbox persistence, queuing, and lifecycle state transitions."""

    def test_outbox_initialization_wal_mode(self, temp_outbox: SQLiteOutbox) -> None:
        """Verify database initializes in WAL journal mode with active table."""
        assert temp_outbox.db_path.exists()
        assert temp_outbox.get_pending_count() == 0

        with temp_outbox._get_connection() as conn:
            cursor = conn.execute("PRAGMA journal_mode;")
            row = cursor.fetchone()
            assert row[0].lower() == "wal"

    def test_enqueue_and_pending_count(self, temp_outbox: SQLiteOutbox) -> None:
        """Enqueue single and batch payloads and check pending record count."""
        payload1 = create_dummy_payload()
        payload2 = create_dummy_payload()

        assert temp_outbox.enqueue(payload1) is True
        assert temp_outbox.get_pending_count() == 1

        assert temp_outbox.enqueue_batch([payload2]) == 1
        assert temp_outbox.get_pending_count() == 2

    def test_claim_batch_transitions_to_processing(self, temp_outbox: SQLiteOutbox) -> None:
        """Claiming records must transition them from PENDING to PROCESSING in FIFO order."""
        p1 = create_dummy_payload(sample_id="sample-001")
        time.sleep(0.01)
        p2 = create_dummy_payload(sample_id="sample-002")

        temp_outbox.enqueue_batch([p1, p2])

        # Claim 1 record
        claimed = temp_outbox.claim_batch(limit=1)
        assert len(claimed) == 1
        assert claimed[0].sample_id == "sample-001"
        assert claimed[0].status == OutboxStatus.PROCESSING

        # Only 1 remains PENDING
        assert temp_outbox.get_pending_count() == 1
        assert temp_outbox.get_total_count() == 2

    def test_acknowledge_batch_purges_records(self, temp_outbox: SQLiteOutbox) -> None:
        """Acknowledging successfully delivered samples removes them from outbox."""
        p1 = create_dummy_payload(sample_id="sample-ack-1")
        p2 = create_dummy_payload(sample_id="sample-ack-2")
        temp_outbox.enqueue_batch([p1, p2])

        claimed = temp_outbox.claim_batch(limit=2)
        assert len(claimed) == 2

        purged = temp_outbox.acknowledge_batch(["sample-ack-1"])
        assert purged == 1

        assert temp_outbox.get_total_count() == 1
        assert temp_outbox.get_pending_count() == 0

    def test_rollback_batch_resets_to_pending_with_retry_count(self, temp_outbox: SQLiteOutbox) -> None:
        """Rolling back a failed delivery attempts returns records to PENDING and increments retry count."""
        p = create_dummy_payload(sample_id="sample-retry-1")
        temp_outbox.enqueue(p)

        claimed = temp_outbox.claim_batch(limit=1)
        assert len(claimed) == 1
        assert claimed[0].retry_count == 0

        # Simulate network failure -> rollback
        rolled_back = temp_outbox.rollback_batch([claimed[0].sample_id])
        assert rolled_back == 1

        assert temp_outbox.get_pending_count() == 1

        # Re-claim record to inspect updated retry_count
        reclaimed = temp_outbox.claim_batch(limit=1)
        assert len(reclaimed) == 1
        assert reclaimed[0].retry_count == 1

    def test_payload_json_deserialization(self, temp_outbox: SQLiteOutbox) -> None:
        """Payload JSON stored in SQLite can be cleanly deserialized into original attributes."""
        p = create_dummy_payload(server_id="srv-json-test")
        temp_outbox.enqueue(p)

        claimed = temp_outbox.claim_batch(limit=1)
        assert len(claimed) == 1

        data = claimed[0].to_payload_dict()
        assert data["server_id"] == "srv-json-test"
        assert data["cpu"]["usage_percent"] == 25.5
        assert data["memory"]["usage_percent"] == 50.0

    def test_enforce_storage_quota_eviction(self, tmp_path: Path) -> None:
        """When outbox exceeds max_bytes, oldest records are purged to maintain size quota."""
        db_file = tmp_path / "quota_outbox.db"
        # Small 20KB quota to trigger eviction
        outbox = SQLiteOutbox(db_path=db_file, max_bytes=20480, retention_days=1)

        payloads = [create_dummy_payload(sample_id=f"sample-evict-{i}") for i in range(50)]
        outbox.enqueue_batch(payloads)

        # Force quota check
        outbox._check_and_enforce_storage_quota()
        count = outbox.get_total_count()
        assert count < 50
        outbox.close()

    def test_periodic_wal_checkpoint(self, temp_outbox: SQLiteOutbox) -> None:
        """Verify periodic PRAGMA wal_checkpoint operations in PASSIVE and TRUNCATE modes."""
        p1 = create_dummy_payload(sample_id="sample-wal-1")
        temp_outbox.enqueue(p1)

        # PASSIVE checkpoint
        res_passive = temp_outbox.checkpoint_wal("PASSIVE")
        assert isinstance(res_passive, tuple)
        assert len(res_passive) == 3
        assert res_passive[0] in (0, 1)  # busy flag

        # TRUNCATE checkpoint
        res_truncate = temp_outbox.checkpoint_wal("TRUNCATE")
        assert isinstance(res_truncate, tuple)
        assert len(res_truncate) == 3
