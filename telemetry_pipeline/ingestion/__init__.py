"""Ingestion package for GreenOps Telemetry Pipeline."""

from telemetry_pipeline.ingestion.telemetry_ingestion import (
    IngestionError,
    IngestionResult,
    TelemetryIngestor,
)

__all__ = ["IngestionError", "IngestionResult", "TelemetryIngestor"]
