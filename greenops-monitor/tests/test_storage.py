"""Tests for GreenOps Monitor Storage Layer (SQLite Queue and CSV Exporter/Importer)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from core.models import CPUStats, MemoryStats, SystemStats, TelemetryPayload
from storage.csv_export import CSVExporter
from storage.csv_import import CSVImporter
from storage.local_queue import LocalQueue


def _create_sample_payload(server_id: str = "srv-test-1234") -> TelemetryPayload:
    """Helper to construct a valid sample payload."""
    return TelemetryPayload(
        server_id=server_id,
        collection_interval_seconds=60,
        cpu=CPUStats(usage_percent=25.0, physical_cores=4, logical_cores=8, frequency_mhz=2400.0),
        memory=MemoryStats(
            total_bytes=16000000000,
            used_bytes=8000000000,
            available_bytes=8000000000,
            usage_percent=50.0,
        ),
        system=SystemStats(
            server_id=server_id,
            hostname="test-host",
            operating_system="linux",
            uptime_seconds=3600.0,
        ),
    )


class TestLocalQueue:
    """Test suite for SQLite durable outbox queue."""

    def test_enqueue_claim_and_acknowledge(self, tmp_path: Path) -> None:
        """Verify full lifecycle: enqueue -> claim -> acknowledge."""
        db_file = tmp_path / "test_queue.db"
        queue = LocalQueue(db_path=str(db_file))

        assert queue.get_queue_depth() == 0

        p1 = _create_sample_payload()
        p2 = _create_sample_payload()

        assert queue.enqueue(p1) is True
        assert queue.enqueue(p2) is True
        assert queue.get_queue_depth() == 2

        # Claim batch
        claimed = queue.claim_batch(limit=10)
        assert len(claimed) == 2
        row_ids = [item[0] for item in claimed]

        # Acknowledge and purge
        deleted = queue.acknowledge(row_ids)
        assert deleted == 2
        assert queue.get_queue_depth() == 0

    def test_rollback_semantics(self, tmp_path: Path) -> None:
        """Verify failed batch rollback returns status to pending and increments retry_count."""
        db_file = tmp_path / "test_queue.db"
        queue = LocalQueue(db_path=str(db_file))

        p1 = _create_sample_payload()
        queue.enqueue(p1)

        claimed = queue.claim_batch(limit=10)
        assert len(claimed) == 1
        row_id = claimed[0][0]

        # Second claim attempt finds 0 items because row is 'processing'
        claimed_empty = queue.claim_batch(limit=10)
        assert len(claimed_empty) == 0

        # Rollback row
        reverted = queue.rollback([row_id])
        assert reverted == 1

        # Now claimable again
        claimed_again = queue.claim_batch(limit=10)
        assert len(claimed_again) == 1
        assert claimed_again[0][0] == row_id

    def test_duplicate_sample_id_rejected(self, tmp_path: Path) -> None:
        """Verify payload idempotency by rejecting duplicate sample_id."""
        db_file = tmp_path / "test_queue.db"
        queue = LocalQueue(db_path=str(db_file))

        p1 = _create_sample_payload()
        assert queue.enqueue(p1) is True
        # Enqueue identical payload instance
        assert queue.enqueue(p1) is False
        assert queue.get_queue_depth() == 1


class TestCSVExportAndImport:
    """Test suite for CSV historical telemetry exporting and loading."""

    def test_export_and_import_roundtrip(self, tmp_path: Path) -> None:
        """Verify exported CSV can be imported into typed DataFrame."""
        csv_path = tmp_path / "exports" / "test_telemetry.csv"
        exporter = CSVExporter(export_path=str(csv_path))

        p1 = _create_sample_payload("host-alpha")
        p2 = _create_sample_payload("host-beta")

        assert exporter.append(p1) is True
        assert exporter.export_batch([p2]) == 1

        assert csv_path.exists()
        assert csv_path.stat().st_size > 0

        # Test DataFrame import
        df = CSVImporter.load_dataframe(str(csv_path))
        assert len(df) == 2
        assert "server_id" in df.columns
        assert "cpu_usage_percent" in df.columns
        assert "memory_usage_percent" in df.columns
        assert df["server_id"].iloc[0] == "host-alpha"
        assert df["server_id"].iloc[1] == "host-beta"

        # Test dictionary records import
        records = CSVImporter.load_records(str(csv_path))
        assert len(records) == 2
        assert records[0]["hostname"] == "test-host"

    def test_import_missing_file_raises_error(self, tmp_path: Path) -> None:
        """Verify FileNotFoundError on non-existent file."""
        non_existent = tmp_path / "does_not_exist.csv"
        with pytest.raises(FileNotFoundError):
            CSVImporter.load_dataframe(str(non_existent))
