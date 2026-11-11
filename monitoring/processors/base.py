"""GreenOps Metric Processors Base Contract and Pipeline Architecture.

Defines the abstract processor interface (BaseProcessor) and composable chain
(ProcessorPipeline) for streaming and batch transformation, metric enrichment,
downsampling aggregation, and anomaly tagging.
"""

from __future__ import annotations

import abc
import logging
from typing import Any, Dict, List, Optional, Sequence, Union

from monitoring.formatters.telemetry import (
    NormalizedMetric,
    NormalizedTelemetry,
    SystemTelemetryPayload,
)

logger = logging.getLogger("greenops.monitoring.processors.base")


class BaseProcessor(abc.ABC):
    """Abstract base class for all GreenOps metric processors."""

    def __init__(self, name: Optional[str] = None, enabled: bool = True) -> None:
        """Initialize base processor attributes.

        Args:
            name: Human-readable identifier for this processor stage.
            enabled: Whether this processor actively transforms data.
        """
        self.name: str = name or self.__class__.__name__
        self.enabled: bool = enabled
        self.logger: logging.Logger = logging.getLogger(f"greenops.monitoring.processors.{self.name}")

    @abc.abstractmethod
    def process(
        self,
        telemetry: Union[NormalizedTelemetry, SystemTelemetryPayload],
    ) -> Optional[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
        """Transform, enrich, or filter an individual telemetry record.

        Args:
            telemetry: Inbound telemetry payload (NormalizedTelemetry or SystemTelemetryPayload).

        Returns:
            Optional[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
                Enriched/transformed payload, or None if the record is filtered out.
        """
        raise NotImplementedError("Processors must implement process()")

    def process_batch(
        self,
        batch: Sequence[Union[NormalizedTelemetry, SystemTelemetryPayload]],
    ) -> List[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
        """Process a collection of telemetry records sequentially.

        Filters out any payloads that evaluate to None.

        Args:
            batch: Sequence of inbound telemetry records.

        Returns:
            List[Union[NormalizedTelemetry, SystemTelemetryPayload]]: Processed records.
        """
        if not self.enabled:
            return list(batch)

        processed: List[Union[NormalizedTelemetry, SystemTelemetryPayload]] = []
        for item in batch:
            try:
                res = self.process(item)
                if res is not None:
                    processed.append(res)
            except Exception as exc:
                self.logger.error("Processor '%s' failed on record: %s", self.name, exc, exc_info=True)
                # Fail-safe: keep original record rather than dropping data silently
                processed.append(item)

        return processed


class ProcessorPipeline:
    """Sequential processing chain executing multiple processors in series."""

    def __init__(self, processors: Optional[Sequence[BaseProcessor]] = None) -> None:
        """Initialize pipeline with ordered processors.

        Args:
            processors: Optional initial sequence of BaseProcessor instances.
        """
        self._processors: List[BaseProcessor] = list(processors or [])

    def add_processor(self, processor: BaseProcessor) -> ProcessorPipeline:
        """Append a processor to the end of the execution chain."""
        self._processors.append(processor)
        return self

    @property
    def processors(self) -> List[BaseProcessor]:
        """Return shallow copy of configured processors."""
        return list(self._processors)

    def execute(
        self,
        telemetry: Union[NormalizedTelemetry, SystemTelemetryPayload],
    ) -> Optional[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
        """Pass a single record through all enabled processors sequentially.

        If any processor returns None (filtered), execution halts and None is returned.
        """
        current: Optional[Union[NormalizedTelemetry, SystemTelemetryPayload]] = telemetry
        for proc in self._processors:
            if not proc.enabled:
                continue
            if current is None:
                break
            try:
                current = proc.process(current)
            except Exception as exc:
                logger.error("Pipeline stage '%s' failed: %s", proc.name, exc, exc_info=True)
                # Keep moving with pre-stage state on failure

        return current

    def execute_batch(
        self,
        batch: Sequence[Union[NormalizedTelemetry, SystemTelemetryPayload]],
    ) -> List[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
        """Pass a batch of telemetry records through each stage in the pipeline."""
        current_batch: List[Union[NormalizedTelemetry, SystemTelemetryPayload]] = list(batch)
        for proc in self._processors:
            if not proc.enabled:
                continue
            current_batch = proc.process_batch(current_batch)

        return current_batch

