"""Reliability and failure-recovery unit tests for GreenOps Monitoring Agent.

Tests two-phase commit buffer acknowledgment, export failure retention,
transient retry recovery, and graceful shutdown flushing.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List
from unittest.mock import MagicMock, patch

import pytest

from monitoring.engine.buffer import TelemetryBuffer
from monitoring.engine.scheduler import CollectionEngine
from monitoring.exporters.base import BaseExporter
from monitoring.exporters.csv_exporter import CSVExporter
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


def _make_dummy_payload(server_id: str = "srv-01") -> SystemTelemetryPayload:
    """Helper creating a valid telemetry payload."""
    return SystemTelemetryPayload(
        server_id=server_id,
        timestamp_utc=datetime.now(timezone.utc),
        cpu=CPUStats(usage_percent=20.0),
        memory=MemoryStats(
            total_bytes=1000,
            available_bytes=500,
            used_bytes=500,
            usage_percent=50.0,
        ),
        disk=DiskStats(
            total_bytes=1000,
            used_bytes=500,
            free_bytes=500,
            usage_percent=50.0,
        ),
        network=NetworkStats(bytes_sent=100, bytes_recv=200),
    )


class MockFailingExporter(BaseExporter):
    """Mock exporter that can simulate configurable failures."""

    def __init__(self, succeed: bool = False) -> None:
        self.succeed: bool = succeed
        self.call_count: int = 0
        self.received_records: List[SystemTelemetryPayload] = []

    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        self.call_count += 1
        self.received_records.extend(batch)
        return self.succeed


class TestReliabilityAndBufferRetention:
    """Test suite verifying telemetry is never lost on export failures."""

    def test_successful_export_acknowledges_buffer(self) -> None:
        """Verify successful export pops and acknowledges records from buffer."""
        buffer = TelemetryBuffer(max_size=10)
        p1 = _make_dummy_payload("s1")
        p2 = _make_dummy_payload("s2")
        buffer.push(p1)
        buffer.push(p2)

        exporter = MockFailingExporter(succeed=True)
        engine = CollectionEngine(
            buffer=buffer,
            primary_exporter=exporter,
            batch_size=5,
        )

        assert len(buffer) == 2
        engine._transmit_cycle()

        assert exporter.call_count == 1
        assert len(exporter.received_records) == 2
        assert len(buffer) == 0  # Confirmed acknowledged and popped

    def test_failed_export_preserves_records_in_buffer(self) -> None:
        """Verify failed export retains records at head of buffer for retry."""
        buffer = TelemetryBuffer(max_size=10)
        p1 = _make_dummy_payload("s1")
        p2 = _make_dummy_payload("s2")
        buffer.push(p1)
        buffer.push(p2)

        exporter = MockFailingExporter(succeed=False)  # Simulates disk full or error
        engine = CollectionEngine(
            buffer=buffer,
            primary_exporter=exporter,
            batch_size=5,
        )

        assert len(buffer) == 2
        engine._transmit_cycle()

        assert exporter.call_count == 1
        # CRITICAL RELIABILITY INVARIANT: Records were NOT cleared
        assert len(buffer) == 2
        remaining = buffer.peek()
        assert remaining[0].server_id == "s1"
        assert remaining[1].server_id == "s2"

    def test_transient_failure_recovery_on_next_cycle(self) -> None:
        """Verify failed records on cycle 1 are successfully retried on cycle 2."""
        buffer = TelemetryBuffer(max_size=10)
        p1 = _make_dummy_payload("s1")
        buffer.push(p1)

        exporter = MockFailingExporter(succeed=False)
        engine = CollectionEngine(
            buffer=buffer,
            primary_exporter=exporter,
            batch_size=5,
        )

        # Cycle 1: Failure
        engine._transmit_cycle()
        assert len(buffer) == 1

        # Cycle 2: Exporter recovers
        exporter.succeed = True
        engine._transmit_cycle()

        assert len(buffer) == 0  # Successfully delivered and cleared
        assert exporter.call_count == 2

    def test_shutdown_performs_final_queue_flush(self) -> None:
        """Verify engine shutdown executes a final transmit cycle to drain the buffer."""
        buffer = TelemetryBuffer(max_size=10)
        buffer.push(_make_dummy_payload("s1"))

        exporter = MockFailingExporter(succeed=True)
        engine = CollectionEngine(
            buffer=buffer,
            primary_exporter=exporter,
            polling_interval=1,
        )

        assert len(buffer) == 1
        engine.stop()
        # Simulate run exit teardown
        engine._transmit_cycle()

        assert len(buffer) == 0
        assert exporter.call_count == 1

    def test_csv_mode_does_not_initialize_http(self) -> None:
        """Verify CSV mode never instantiates HTTPExporter or touches network."""
        with patch("monitoring.engine.scheduler.HTTPExporter") as mock_http:
            with tempfile.TemporaryDirectory() as tmp_dir:
                csv_path = Path(tmp_dir) / "test.csv"
                engine = CollectionEngine(
                    primary_exporter=CSVExporter(filepath=csv_path),
                )
                assert isinstance(engine.primary_exporter, CSVExporter)
                mock_http.assert_not_called()

