"""GreenOps Monitoring Exporter Base Module.

Defines the abstract interface for telemetry delivery pipelines.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from monitoring.formatters.telemetry import SystemTelemetryPayload


class BaseExporter(ABC):
    """Abstract Base Class for telemetry data exporters."""

    @abstractmethod
    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        """Transmit or persist a batch of telemetry payloads."""
        raise NotImplementedError("Exporters must implement the export() method.")

