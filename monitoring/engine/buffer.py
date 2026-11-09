"""GreenOps Monitoring Telemetry In-Memory Buffer.

Provides a thread-safe ring buffer for telemetry payloads with backpressure
detection, oldest-record eviction, and two-phase retrieval (peek / ack) capabilities.

Durability Limitations:
    This buffer is an in-memory queue. Data residing in the buffer is volatile and
    will not survive sudden process crashes (SIGKILL) or host power outages.
    Durability across network partitions or backend ingestion downtime is achieved
    in Architecture 2 by pairing this buffer with a local filesystem fallback sink
    (FileExporter / CSVExporter) that flushes records to persistent storage.
"""

from __future__ import annotations

import collections
import logging
import threading
from typing import Deque, List, Optional

from monitoring.config.settings import settings
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.engine.buffer")


class TelemetryBuffer:
    """Thread-safe ring buffer for queuing telemetry payloads before export.

    Implements a two-phase retrieval pattern (peek -> export -> ack) to guarantee
    that records are never discarded prior to confirmed export acknowledgment.
    """

    def __init__(self, max_size: Optional[int] = None) -> None:
        """Initialize the buffer with bounded capacity and thread synchronization.

        Args:
            max_size: Maximum records stored before oldest-item eviction triggers.
        """
        self.max_size: int = max_size or settings.buffer_max_size
        self._buffer: Deque[SystemTelemetryPayload] = collections.deque()
        self._lock: threading.Lock = threading.Lock()
        self._dropped_count: int = 0

    def push(self, payload: SystemTelemetryPayload) -> bool:
        """Enqueue a telemetry payload with oldest-record eviction under backpressure.

        Overflow Policy:
            When len(_buffer) reaches max_size, the oldest record at the head of
            the queue is evicted and discarded (FIFO eviction) to allow recent
            metrics to be ingested, incrementing dropped_count.

        Args:
            payload: Validated SystemTelemetryPayload instance.

        Returns:
            bool: True if inserted without eviction, False if eviction occurred.
        """
        evicted = False
        with self._lock:
            if len(self._buffer) >= self.max_size:
                self._buffer.popleft()
                self._dropped_count += 1
                evicted = True
                logger.warning(
                    "TelemetryBuffer capacity reached (%d items); dropping oldest record. "
                    "Cumulative dropped: %d",
                    self.max_size,
                    self._dropped_count,
                )

            self._buffer.append(payload)

        return not evicted

    def peek(self, batch_size: Optional[int] = None) -> List[SystemTelemetryPayload]:
        """Inspect up to batch_size records from the head without removing them.

        Phase 1 of two-phase export: allows exporters to attempt transmission
        while records remain safely buffered.

        Args:
            batch_size: Maximum number of records to inspect. If None, inspects all.

        Returns:
            List[SystemTelemetryPayload]: Shallow copy of buffered records.
        """
        with self._lock:
            available = len(self._buffer)
            count = available if batch_size is None else min(batch_size, available)
            return [self._buffer[i] for i in range(count)]

    def ack(self, count: int) -> int:
        """Acknowledge successful export and remove count records from the head.

        Phase 2 of two-phase export: called only after confirmed successful delivery.

        Args:
            count: Number of records to remove from the head.

        Returns:
            int: Actual number of records popped.
        """
        popped = 0
        with self._lock:
            actual = min(count, len(self._buffer))
            for _ in range(actual):
                self._buffer.popleft()
                popped += 1

        return popped

    def requeue(self, items: List[SystemTelemetryPayload]) -> None:
        """Prepend records back to the head of the buffer after an export failure.

        Used when an external caller has popped records and needs to restore them.

        Args:
            items: Records to restore to the buffer head.
        """
        if not items:
            return

        with self._lock:
            for item in reversed(items):
                if len(self._buffer) < self.max_size:
                    self._buffer.appendleft(item)
                else:
                    self._dropped_count += 1
                    logger.warning(
                        "TelemetryBuffer overflow during requeue; dropped record. Cumulative dropped: %d",
                        self._dropped_count,
                    )

    def flush(self, batch_size: Optional[int] = None) -> List[SystemTelemetryPayload]:
        """Atomically pop up to batch_size records from the head of the buffer.

        Preserved for direct-pop callers and backward compatibility.

        Args:
            batch_size: Maximum number of records to extract. If None, pops all.

        Returns:
            List[SystemTelemetryPayload]: Popped records.
        """
        items: List[SystemTelemetryPayload] = []
        with self._lock:
            available = len(self._buffer)
            count = available if batch_size is None else min(batch_size, available)
            for _ in range(count):
                items.append(self._buffer.popleft())

        return items

    def __len__(self) -> int:
        """Return the current count of buffered records."""
        with self._lock:
            return len(self._buffer)

    @property
    def is_empty(self) -> bool:
        """Check whether the buffer contains zero records."""
        with self._lock:
            return len(self._buffer) == 0

    @property
    def dropped_count(self) -> int:
        """Total cumulative records dropped due to capacity overflow."""
        with self._lock:
            return self._dropped_count

    def clear(self) -> None:
        """Discard all buffered records."""
        with self._lock:
            self._buffer.clear()
