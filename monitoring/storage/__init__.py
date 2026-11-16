"""GreenOps Monitoring Local Storage and Outbox Subpackage.

Provides durable, embedded persistence mechanisms (such as SQLite in WAL mode)
to guarantee zero telemetry data loss during network partitions or backend downtime.
"""

from __future__ import annotations

from monitoring.storage.outbox import OutboxRecord, OutboxStatus, SQLiteOutbox

__all__ = [
    "SQLiteOutbox",
    "OutboxRecord",
    "OutboxStatus",
]
