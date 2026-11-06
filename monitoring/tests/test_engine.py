"""Unit tests for GreenOps TelemetryBuffer and state management.

Tests thread-safe buffering, ring buffer eviction under capacity limits,
and FIFO batch flushing semantics.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from monitoring.engine.buffer import TelemetryBuffer
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


def _create_dummy_payload(index: int) -> SystemTelemetryPayload:
    """Helper to generate dummy payloads with distinguishable identifiers."""
    return SystemTelemetryPayload(
        server_id=f"server-test-{index}",
        timestamp_utc=datetime.now(timezone.utc),
        cpu=CPUStats(usage_percent=float(index % 100)),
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
        network=NetworkStats(bytes_sent=index, bytes_recv=index),
    )


class TestTelemetryBuffer:
    """Test suite for TelemetryBuffer operations."""

    def test_buffer_push_and_fifo_order(self) -> None:
        """Verify items are stored and flushed in FIFO order."""
        buf = TelemetryBuffer(max_size=10)
        p1 = _create_dummy_payload(1)
        p2 = _create_dummy_payload(2)

        buf.push(p1)
        buf.push(p2)

        assert len(buf) == 2
        assert not buf.is_empty

        flushed = buf.flush()
        assert len(flushed) == 2
        assert flushed[0].server_id == "server-test-1"
        assert flushed[1].server_id == "server-test-2"
        assert buf.is_empty

    def test_ring_buffer_eviction_at_capacity(self) -> None:
        """Verify buffer evicts the oldest item when pushing beyond max_size."""
        max_size = 3
        buf = TelemetryBuffer(max_size=max_size)

        p1 = _create_dummy_payload(1)
        p2 = _create_dummy_payload(2)
        p3 = _create_dummy_payload(3)
        p4 = _create_dummy_payload(4)  # Triggers eviction of p1

        buf.push(p1)
        buf.push(p2)
        buf.push(p3)
        assert len(buf) == 3
        assert buf.dropped_count == 0

        # Push beyond limit
        success = buf.push(p4)
        assert success is False  # Eviction flag
        assert len(buf) == 3
        assert buf.dropped_count == 1

        # Confirm p1 was evicted and remaining order is p2, p3, p4
        remaining = buf.flush()
        assert [p.server_id for p in remaining] == [
            "server-test-2",
            "server-test-3",
            "server-test-4",
        ]

    def test_flush_with_batch_size_limit(self) -> None:
        """Verify flush with explicit batch_size pops only the requested slice."""
        buf = TelemetryBuffer(max_size=10)
        for i in range(5):
            buf.push(_create_dummy_payload(i))

        assert len(buf) == 5

        # Extract only 2 items
        batch_1 = buf.flush(batch_size=2)
        assert len(batch_1) == 2
        assert [p.server_id for p in batch_1] == ["server-test-0", "server-test-1"]
        assert len(buf) == 3

        # Extract remaining
        batch_2 = buf.flush(batch_size=10)
        assert len(batch_2) == 3
        assert buf.is_empty

    def test_clear_buffer(self) -> None:
        """Verify clear empties all contents."""
        buf = TelemetryBuffer(max_size=5)
        buf.push(_create_dummy_payload(1))
        buf.push(_create_dummy_payload(2))

        assert len(buf) == 2
        buf.clear()
        assert len(buf) == 0
        assert buf.is_empty

