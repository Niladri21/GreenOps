"""Schema Validation Engine for normalized telemetry records."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

logger = logging.getLogger("greenops.telemetry_pipeline.validation.schema")


class NormalizedTelemetryRecord(BaseModel):
    """Strict schema for a normalized GreenOps telemetry observation."""

    model_config = ConfigDict(extra="ignore")

    resource_id: str = Field(..., min_length=1, description="Canonical resource identifier.")
    timestamp_utc: datetime = Field(..., description="UTC timestamp of the metric observation.")

    # CPU metrics
    cpu_utilization_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    cpu_physical_cores: Optional[int] = Field(default=None, ge=1)
    cpu_logical_cores: Optional[int] = Field(default=None, ge=1)
    cpu_frequency_mhz: Optional[float] = Field(default=None, ge=0.0)

    # Memory metrics
    memory_total_bytes: Optional[int] = Field(default=None, ge=0)
    memory_used_bytes: Optional[int] = Field(default=None, ge=0)
    memory_available_bytes: Optional[int] = Field(default=None, ge=0)
    memory_utilization_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    swap_total_bytes: Optional[int] = Field(default=None, ge=0)
    swap_used_bytes: Optional[int] = Field(default=None, ge=0)
    swap_utilization_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)

    # Disk metrics
    disk_total_bytes: Optional[int] = Field(default=None, ge=0)
    disk_used_bytes: Optional[int] = Field(default=None, ge=0)
    disk_free_bytes: Optional[int] = Field(default=None, ge=0)
    disk_utilization_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    disk_read_bytes_per_sec: Optional[float] = Field(default=None, ge=0.0)
    disk_write_bytes_per_sec: Optional[float] = Field(default=None, ge=0.0)
    disk_read_ops: Optional[int] = Field(default=None, ge=0)
    disk_write_ops: Optional[int] = Field(default=None, ge=0)

    # Network metrics
    network_download_bytes_per_sec: Optional[float] = Field(default=None, ge=0.0)
    network_upload_bytes_per_sec: Optional[float] = Field(default=None, ge=0.0)
    network_in_bytes: Optional[int] = Field(default=None, ge=0)
    network_out_bytes: Optional[int] = Field(default=None, ge=0)
    network_packets_received: Optional[int] = Field(default=None, ge=0)
    network_packets_sent: Optional[int] = Field(default=None, ge=0)
    network_errors_in: Optional[int] = Field(default=None, ge=0)
    network_errors_out: Optional[int] = Field(default=None, ge=0)
    network_dropped_in: Optional[int] = Field(default=None, ge=0)
    network_dropped_out: Optional[int] = Field(default=None, ge=0)

    # System metadata
    system_uptime_seconds: Optional[float] = Field(default=None, ge=0.0)
    system_hostname: Optional[str] = Field(default=None)
    system_operating_system: Optional[str] = Field(default=None)
    system_architecture: Optional[str] = Field(default=None)
    agent_version: Optional[str] = Field(default=None)

    @field_validator("resource_id")
    @classmethod
    def validate_resource_id_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s or s.lower() == "none" or s.lower() == "null":
            raise ValueError("resource_id cannot be blank or null string.")
        return s


class SchemaValidator:
    """Validates records against the canonical schema without breaking batch execution."""

    def validate_record(self, record: Dict[str, Any]) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
        """Validate single dictionary record against NormalizedTelemetryRecord.

        Returns:
            Tuple of (is_valid, validated_dict_or_none, error_message_or_none)
        """
        try:
            model = NormalizedTelemetryRecord.model_validate(record)
            return True, model.model_dump(mode="python"), None
        except Exception as exc:
            return False, None, str(exc)

    def validate_batch(
        self, records: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validate a list of normalized records, partitioning into valid and invalid.

        Returns:
            Tuple of (valid_records, rejected_records_with_reasons)
        """
        valid: List[Dict[str, Any]] = []
        invalid: List[Dict[str, Any]] = []

        for idx, rec in enumerate(records):
            is_valid, clean_rec, err = self.validate_record(rec)
            if is_valid and clean_rec is not None:
                valid.append(clean_rec)
            else:
                invalid.append({
                    "record_index": idx,
                    "record": rec,
                    "rejection_reason": err or "Unknown validation error",
                })

        return valid, invalid
