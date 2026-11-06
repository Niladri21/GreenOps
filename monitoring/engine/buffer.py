"""GreenOps Monitoring Telemetry In-Memory Buffer.

Provides a thread-safe ring buffer for telemetry payloads with backpressure
detection, oldest-record eviction, and batch extraction capabilities.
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
    """Thread-safe ring buffer for queuing telemetry payloads before export."""

    def __init__(self, max_size: Optional[int] = None) -> None:
        self.max_size: int = max_size or settings.buffer_max_size
        self._buffer: Deque[SystemTelemetryPayload] = collections.deque()
        self._lock: threading.Lock = threading.Lock()
        self._dropped_count: int = 0

    def push(self, payload: SystemTelemetryPayload) -> bool:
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

    def flush(self, batch_size: Optional[int] = None) -> List[SystemTelemetryPayload]:
        items: List[SystemTelemetryPayload] = []
        with self._lock:
            available = len(self._buffer)
            count = available if batch_size is None else min(batch_size, available)
            for _ in range(count):
                items.append(self._buffer.popleft())

        return items

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer)

    @property
    def is_empty(self) -> bool:
        with self._lock:
            return len(self._buffer) == 0

    @property
    def dropped_count(self) -> int:
        with self._lock:
            return self._dropped_count

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()

