"""Telemetry Ingestion Layer for GreenOps.

Responsible for:
1. Ingesting single records or batches from the Monitoring Agent (Section 6 JSON,
   CommonTelemetryPayload, flat CSV rows, or dictionary mappings).
2. Isolating malformed records into a quarantine record set without failing the batch.
3. Preserving original timestamps, machine identity, and metadata provenance.
4. Providing a clean, structured IngestionResult for downstream normalization.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Union

logger = logging.getLogger("greenops.telemetry_pipeline.ingestion")


@dataclass(frozen=True)
class IngestionError:
    """Record of an individual malformed telemetry item that failed ingestion."""

    raw_item: Any
    reason: str
    error_type: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict[str, Any]:
        """Serialize error record."""
        return {
            "reason": self.reason,
            "error_type": self.error_type,
            "timestamp": self.timestamp.isoformat(),
            "raw_item_repr": str(self.raw_item)[:250],
        }


@dataclass
class IngestionResult:
    """Standard container returned by the TelemetryIngestor."""

    batch_id: str
    valid_records: List[Dict[str, Any]] = field(default_factory=list)
    rejected_records: List[IngestionError] = field(default_factory=list)
    ingested_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total_count(self) -> int:
        return len(self.valid_records) + len(self.rejected_records)

    @property
    def valid_count(self) -> int:
        return len(self.valid_records)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected_records)

    @property
    def success_rate(self) -> float:
        if self.total_count == 0:
            return 1.0
        return self.valid_count / self.total_count

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "total_count": self.total_count,
            "valid_count": self.valid_count,
            "rejected_count": self.rejected_count,
            "success_rate": round(self.success_rate, 4),
            "ingested_at": self.ingested_at.isoformat(),
        }


class TelemetryIngestor:
    """Production-grade ingestion engine for heterogeneous GreenOps telemetry."""

    def __init__(self, quarantine_limit: int = 1000) -> None:
        """Initialize the ingestor.

        Args:
            quarantine_limit: Maximum number of rejected items to retain in memory for diagnostics.
        """
        self.quarantine_limit = quarantine_limit

    def ingest_single(self, record: Any) -> IngestionResult:
        """Ingest a single telemetry record."""
        return self.ingest_batch([record])

    def ingest_batch(self, items: Iterable[Any]) -> IngestionResult:
        """Ingest an iterable batch of telemetry items.

        Extracts raw dictionary representation from:
        - SystemTelemetryPayload (Section 6 agent JSON)
        - CommonTelemetryPayload
        - Dict or Mapping objects
        - JSON strings
        - Pydantic BaseModel instances
        """
        batch_id = str(uuid.uuid4())
        valid: List[Dict[str, Any]] = []
        rejected: List[IngestionError] = []

        for idx, item in enumerate(items):
            try:
                dict_repr = self._extract_dict(item)
                if not dict_repr or not isinstance(dict_repr, Mapping):
                    raise ValueError(f"Item #{idx} extracted to empty or non-mapping value: {type(dict_repr)}")

                # Basic boundary check: must have some identifier or timestamp
                has_id = any(k in dict_repr for k in ("resource_id", "server_id", "agent_id", "hostname", "system"))
                has_ts = any(k in dict_repr for k in ("timestamp", "timestamp_utc", "collected_at"))

                if not (has_id or has_ts):
                    raise ValueError(f"Item #{idx} lacks identifiable resource_id/agent_id and timestamp.")

                valid.append(dict(dict_repr))
            except Exception as exc:
                logger.warning("Telemetry item #%d rejected during ingestion: %s", idx, exc)
                if len(rejected) < self.quarantine_limit:
                    rejected.append(
                        IngestionError(
                            raw_item=item,
                            reason=str(exc),
                            error_type=type(exc).__name__,
                        )
                    )

        result = IngestionResult(
            batch_id=batch_id,
            valid_records=valid,
            rejected_records=rejected,
        )
        logger.info(
            "Batch %s ingested: %d valid, %d rejected (success rate: %.2f%%)",
            batch_id,
            result.valid_count,
            result.rejected_count,
            result.success_rate * 100,
        )
        return result

    def ingest_json_file(self, filepath: Union[str, Path]) -> IngestionResult:
        """Ingest telemetry records from a JSON or JSONL file."""
        path = Path(filepath)
        if not path.exists():
            return IngestionResult(
                batch_id=str(uuid.uuid4()),
                rejected_records=[
                    IngestionError(raw_item=str(path), reason=f"File not found: {path}", error_type="FileNotFoundError")
                ],
            )

        items: List[Any] = []
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return IngestionResult(batch_id=str(uuid.uuid4()))

            if content.startswith("[") and content.endswith("]"):
                items = json.loads(content)
            else:
                for line in content.splitlines():
                    line = line.strip()
                    if line:
                        items.append(json.loads(line))

        return self.ingest_batch(items)

    def _extract_dict(self, item: Any) -> Dict[str, Any]:
        """Convert arbitrary incoming telemetry payload into standard dictionary."""
        if item is None:
            raise ValueError("Telemetry item is None.")

        if isinstance(item, str):
            item = json.loads(item)

        if isinstance(item, dict):
            return item

        # Check for Section 6 format helper
        if hasattr(item, "to_normalized_agent_dict") and callable(item.to_normalized_agent_dict):
            return item.to_normalized_agent_dict()

        # Check for flat dict serialization helper
        if hasattr(item, "to_flat_dict") and callable(item.to_flat_dict):
            return item.to_flat_dict()

        # Check for Pydantic v2 model_dump
        if hasattr(item, "model_dump") and callable(item.model_dump):
            return item.model_dump(mode="json")

        # Check for Pydantic v1 dict
        if hasattr(item, "dict") and callable(item.dict):
            return item.dict()

        raise TypeError(f"Unsupported telemetry item type: {type(item).__name__}")
