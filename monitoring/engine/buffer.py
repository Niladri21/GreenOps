"""GreenOps Monitoring Telemetry In-Memory Buffer.

Provides a thread-safe ring buffer for telemetry payloads with backpressure
detection, configurable overflow policies ('reject' or 'evict_oldest'),
and two-phase retrieval (peek / ack) capabilities.
"""

from __future__ import annotations

import collections
import logging
import threading
from typing import Deque, List, Optional, Union

from monitoring.config.settings import settings
from monitoring.formatters.telemetry import NormalizedTelemetry, SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.engine.buffer")

TelemetryItem = Union[SystemTelemetryPayload, NormalizedTelemetry]


class TelemetryBuffer:
    """Thread-safe bounded queue for buffering telemetry payloads before export.

    Implements a two-phase retrieval pattern (peek -> export -> ack) to guarantee
    that records are never discarded prior to confirmed export acknowledgment.
    """

    def __init__(
        self,
        max_size: Optional[int] = None,
        overflow_policy: str = "evict_oldest",
    ) -> None:
        """Initialize the buffer with bounded capacity and thread synchronization.

        Args:
            max_size: Maximum records stored before capacity limit applies.
            overflow_policy: 'evict_oldest' (FIFO drop) or 'reject' (backpressure reject).
        """
        self.max_size: int = max_size or getattr(settings, "effective_buffer_capacity", 1000)
        self.overflow_policy: str = overflow_policy.strip().lower()
        self._buffer: Deque[TelemetryItem] = collections.deque()
        self._lock: threading.Lock = threading.Lock()
        self._dropped_count: int = 0
        self._rejected_count: int = 0

    def push(self, payload: TelemetryItem) -> bool:
        """Enqueue a telemetry payload with backpressure and overflow enforcement.

        Policies:
            - 'evict_oldest': Evicts the oldest item at the head of the queue to admit
              the new sample, incrementing dropped_count. Returns False (eviction occurred).
            - 'reject': Refuses new samples when capacity is reached to preserve existing
              unacknowledged telemetry, incrementing rejected_count. Returns False.

        Args:
            payload: Validated SystemTelemetryPayload or NormalizedTelemetry instance.

        Returns:
            bool: True if inserted cleanly without overflow; False if eviction or rejection occurred.
        """
        with self._lock:
            if len(self._buffer) >= self.max_size:
                if self.overflow_policy == "reject":
                    self._rejected_count += 1
                    logger.warning(
                        "TelemetryBuffer is FULL (%d items). Backpressure applied: rejected new sample. Cumulative rejected: %d",
                        self.max_size,
                        self._rejected_count,
                    )
                    return False
                else:
                    # 'evict_oldest' FIFO policy
                    self._buffer.popleft()
                    self._dropped_count += 1
                    logger.warning(
                        "TelemetryBuffer capacity reached (%d items); dropping oldest record. Cumulative dropped: %d",
                        self.max_size,
                        self._dropped_count,
                    )
                    self._buffer.append(payload)
                    return False

            self._buffer.append(payload)
            return True

    def peek(self, batch_size: Optional[int] = None) -> List[TelemetryItem]:
        """Inspect up to batch_size records from the head without removing them.

        Phase 1 of two-phase export: allows exporters to attempt transmission
        while records remain safely buffered.

        Args:
            batch_size: Maximum number of records to inspect. If None, inspects all.

        Returns:
            List[TelemetryItem]: Shallow copy of buffered records.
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

    def requeue(self, items: List[TelemetryItem]) -> None:
        """Prepend records back to the head of the buffer after an export failure.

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

    def flush(self, batch_size: Optional[int] = None) -> List[TelemetryItem]:
        """Atomically pop up to batch_size records from the head of the buffer.

        Preserved for direct-pop callers and backward compatibility.

        Args:
            batch_size: Maximum number of records to extract. If None, pops all.

        Returns:
            List[TelemetryItem]: Popped records.
        """
        items: List[TelemetryItem] = []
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
    def is_full(self) -> bool:
        """Check whether the buffer has reached maximum capacity."""
        with self._lock:
            return len(self._buffer) >= self.max_size

    @property
    def capacity(self) -> int:
        """Maximum record capacity of the buffer."""
        return self.max_size

    @property
    def utilization_ratio(self) -> float:
        """Current capacity utilization fraction between 0.0 and 1.0."""
        with self._lock:
            return (len(self._buffer) / self.max_size) if self.max_size > 0 else 0.0

    @property
    def dropped_count(self) -> int:
        """Total cumulative records dropped due to capacity overflow."""
        with self._lock:
            return self._dropped_count

    @property
    def rejected_count(self) -> int:
        """Total cumulative records rejected under backpressure policy."""
        with self._lock:
            return self._rejected_count

    def clear(self) -> None:
        """Discard all buffered records."""
        with self._lock:
            self._buffer.clear()
