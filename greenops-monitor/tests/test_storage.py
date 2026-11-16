"""Automated tests for GreenOps SQLite Durable Outbox Storage (LocalQueue).

Verifies:
1. Save one real collected sample.
2. Save multiple samples in batch.
3. Application restart (re-instantiation retains pending samples).
4. Duplicate sample_id prevention.
5. Simulate application crash during delivery.
6. Stale inflight recovery.
7. Quarantined records remain accessible and are never purged.
8. Delivered cleanup respects retention and never deletes pending items.
"""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

# Ensure greenops-monitor root is in sys.path
_MONITOR_ROOT = Path(__file__).resolve().parent.parent
if str(_MONITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_MONITOR_ROOT))

import pytest

from collectors.cpu import CPUCollector
from collectors.disk import DiskCollector
from collectors.memory import MemoryCollector
from collectors.network import NetworkCollector
from collectors.system import SystemCollector
from core.models import CPUStats, MemoryStats, TelemetryPayload
from storage.local_queue import LocalQueue, QueueStatus


class TestLocalQueueStorage:
    """Test suite for durable local SQLite queue."""

    def test_save_one_real_collected_sample(self, tmp_path: Path) -> None:
        """Requirement 1: Save one real collected telemetry sample to local SQLite outbox."""
        db_file = tmp_path / "test_queue.db"
        queue = LocalQueue(db_path=db_file)

        # Collect real hardware metrics
        system_stats = SystemCollector().collect()
        assert system_stats is not None

        cpu_stats = CPUCollector().collect()
        mem_stats = MemoryCollector().collect()
        disk_stats = DiskCollector().collect()
        net_stats = NetworkCollector().collect()

        payload = TelemetryPayload(
            server_id=system_stats.server_id,
            system=system_stats,
            cpu=cpu_stats,
            memory=mem_stats,
            disk=disk_stats,
            network=net_stats,
            collection_interval_seconds=60,
            source="real-hardware-test",
        )

        # Save to queue
        success = queue.save_sample(payload)
        assert success is True

        pending = queue.get_pending_samples(limit=10)
        assert len(pending) == 1
        record = pending[0]
        assert record["sample_id"] == payload.sample_id
        assert record["server_id"] == payload.server_id
        assert record["status"] == QueueStatus.PENDING.value
        assert "real-hardware-test" in record["payload_json"]

    def test_save_multiple_samples_in_batch(self, tmp_path: Path) -> None:
        """Requirement 2: Save multiple samples in a single atomic transaction."""
        db_file = tmp_path / "test_queue.db"
        queue = LocalQueue(db_path=db_file)

        samples = []
        for i in range(5):
            samples.append(
                {
                    "sample_id": str(uuid.uuid4()),
                    "server_id": "srv-batch",
                    "cpu": {"usage_percent": 10.0 + i},
                }
            )

        inserted = queue.save_batch(samples)
        assert inserted == 5

        stats = queue.get_queue_statistics()
        assert stats["pending"] == 5
        assert stats["total"] == 5

    def test_restart_application_retains_pending_records(self, tmp_path: Path) -> None:
        """Requirements 3 & 4: Application restart retains pending samples in FIFO order."""
        db_file = tmp_path / "test_restart.db"
        queue1 = LocalQueue(db_path=db_file)

        id1 = str(uuid.uuid4())
        id2 = str(uuid.uuid4())
        queue1.save_sample({"sample_id": id1, "server_id": "srv-1"})
        time.sleep(0.01)  # Ensure distinct created_at
        queue1.save_sample({"sample_id": id2, "server_id": "srv-1"})

        # Simulate agent termination and restart by dropping queue1 instance
        del queue1

        queue2 = LocalQueue(db_path=db_file)
        pending = queue2.get_pending_samples(limit=10)
        assert len(pending) == 2
        assert pending[0]["sample_id"] == id1
        assert pending[1]["sample_id"] == id2

    def test_prevent_duplicate_sample_insertion(self, tmp_path: Path) -> None:
        """Requirement 5: Duplicate sample_id insertion is safely rejected."""
        db_file = tmp_path / "test_dedup.db"
        queue = LocalQueue(db_path=db_file)

        fixed_id = str(uuid.uuid4())
        first_insert = queue.save_sample({"sample_id": fixed_id, "val": 1})
        assert first_insert is True

        # Second attempt with identical sample_id must be rejected
        second_insert = queue.save_sample({"sample_id": fixed_id, "val": 2})
        assert second_insert is False

        stats = queue.get_queue_statistics()
        assert stats["total"] == 1

    def test_simulate_crash_during_delivery_and_stale_inflight_recovery(
        self, tmp_path: Path
    ) -> None:
        """Requirements 6 & 7: Crash during inflight transmission recovered automatically."""
        db_file = tmp_path / "test_crash.db"
        queue = LocalQueue(db_path=db_file, stale_threshold_seconds=1.0)

        sample_id = str(uuid.uuid4())
        queue.save_sample({"sample_id": sample_id, "server_id": "srv-crash"})

        # 1. Mark as inflight for delivery
        marked = queue.mark_inflight([sample_id])
        assert marked == 1
        assert queue.get_queue_statistics()["inflight"] == 1
        assert queue.get_queue_statistics()["pending"] == 0

        # 2. Simulate application crash: agent dies while records are in flight
        # Upon restart, if time exceeded stale_threshold_seconds, recover records
        time.sleep(1.1)

        recovered = queue.recover_stale_inflight(stale_threshold_seconds=1.0)
        assert recovered == 1

        stats = queue.get_queue_statistics()
        assert stats["pending"] == 1
        assert stats["inflight"] == 0

        # Verify record has explanatory error note
        pending = queue.get_pending_samples(limit=1)
        assert "Recovered" in (pending[0]["last_error"] or "")

    def test_quarantined_records_remain_accessible(self, tmp_path: Path) -> None:
        """Requirement 8: Quarantined records are isolated with diagnostic reason and never purged."""
        db_file = tmp_path / "test_quarantine.db"
        queue = LocalQueue(db_path=db_file)

        sample_id = str(uuid.uuid4())
        queue.save_sample({"sample_id": sample_id, "server_id": "srv-q"})

        # Quarantine due to persistent backend schema rejection
        reason = "Backend HTTP 422: Unrecognized metrics format"
        success = queue.quarantine_sample(sample_id, reason)
        assert success is True

        stats = queue.get_queue_statistics()
        assert stats["quarantined"] == 1
        assert stats["pending"] == 0

        # Verify delivered cleanup does NOT delete quarantined samples
        purged = queue.cleanup_delivered_samples(retention_seconds=0.0)
        assert purged == 0

        assert queue.get_queue_statistics()["quarantined"] == 1

    def test_delivered_cleanup_respects_retention_and_spares_pending(
        self, tmp_path: Path
    ) -> None:
        """Verify delivery acknowledgment and safe cleanup."""
        db_file = tmp_path / "test_cleanup.db"
        queue = LocalQueue(db_path=db_file)

        id_delivered = str(uuid.uuid4())
        id_pending = str(uuid.uuid4())

        queue.save_sample({"sample_id": id_delivered, "val": "del"})
        queue.save_sample({"sample_id": id_pending, "val": "pend"})

        queue.mark_delivered([id_delivered])

        stats_before = queue.get_queue_statistics()
        assert stats_before["delivered"] == 1
        assert stats_before["pending"] == 1

        # Purge delivered samples older than 0.0 seconds
        purged = queue.cleanup_delivered_samples(retention_seconds=0.0)
        assert purged == 1

        stats_after = queue.get_queue_statistics()
        assert stats_after["delivered"] == 0
        assert stats_after["pending"] == 1  # Pending sample spared!
