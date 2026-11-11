"""GreenOps Window Metric Aggregator Processor.

Performs tumbling and rolling time-window rollups on high-frequency telemetry streams.
Computes summary statistics (mean, min, max) across compute, memory, storage,
and network metrics for downstream visualization, historical archiving, or ML.
"""

from __future__ import annotations

import collections
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Sequence, Union

from monitoring.formatters.telemetry import (
    MetricQuality,
    MetricQualityStatus,
    NormalizedMetric,
    NormalizedTelemetry,
    ResourceIdentity,
    SystemTelemetryPayload,
)
from monitoring.processors.base import BaseProcessor

logger = logging.getLogger("greenops.monitoring.processors.aggregator")


class WindowAggregatorProcessor(BaseProcessor):
    """Aggregates metrics across time windows per monitored resource."""

    def __init__(
        self,
        window_size_seconds: int = 300,
        target_metrics: Optional[Sequence[str]] = None,
        enabled: bool = True,
    ) -> None:
        """Initialize the window aggregator.

        Args:
            window_size_seconds: Duration of the aggregation window in seconds (default 300s / 5min).
            target_metrics: Subset of metric names to aggregate. If None, aggregates all valid numeric metrics.
            enabled: Whether this processor stage is active.
        """
        super().__init__(name="WindowAggregatorProcessor", enabled=enabled)
        self.window_size_seconds: int = window_size_seconds
        self.target_metrics: Optional[Sequence[str]] = target_metrics
        # Per-resource sample buffer: resource_id -> deque of NormalizedTelemetry
        self._buffers: Dict[str, Deque[NormalizedTelemetry]] = collections.defaultdict(collections.deque)

    def process(
        self,
        telemetry: Union[NormalizedTelemetry, SystemTelemetryPayload],
    ) -> Optional[Union[NormalizedTelemetry, SystemTelemetryPayload]]:
        """Pass-through in streaming mode while buffering for window flushes."""
        if not self.enabled or not isinstance(telemetry, NormalizedTelemetry):
            return telemetry

        res_id = telemetry.resource.resource_id
        buf = self._buffers[res_id]
        buf.append(telemetry)

        # Evict samples older than window_size_seconds
        current_time = telemetry.collected_at or datetime.now(timezone.utc)
        while buf:
            sample_time = buf[0].collected_at or datetime.min.replace(tzinfo=timezone.utc)
            if (current_time - sample_time).total_seconds() > self.window_size_seconds:
                buf.popleft()
            else:
                break

        return telemetry

    def aggregate_window(self, resource_id: str) -> Optional[NormalizedTelemetry]:
        """Compute window aggregate summary for the specified resource."""
        buf = self._buffers.get(resource_id)
        if not buf:
            return None

        samples = list(buf)
        return self._compute_summary(samples)

    def _compute_summary(self, samples: Sequence[NormalizedTelemetry]) -> NormalizedTelemetry:
        """Aggregate a sequence of samples into a single summary NormalizedTelemetry record."""
        if not samples:
            raise ValueError("Cannot aggregate empty sample list.")

        first_sample = samples[0]
        last_sample = samples[-1]
        now = last_sample.collected_at or datetime.now(timezone.utc)

        # Accumulate numeric values per metric_name
        metric_values: Dict[str, List[float]] = collections.defaultdict(list)
        metric_units: Dict[str, str] = {}

        for sample in samples:
            for m in sample.metrics:
                if self.target_metrics and m.metric_name not in self.target_metrics:
                    continue
                if m.value is not None and m.quality.status in (MetricQualityStatus.VALID, MetricQualityStatus.ESTIMATED):
                    metric_values[m.metric_name].append(m.value)
                    metric_units[m.metric_name] = m.unit

        summary_metrics: List[NormalizedMetric] = []
        for name, vals in metric_values.items():
            if not vals:
                continue

            unit = metric_units.get(name, "unknown")
            avg_val = sum(vals) / len(vals)
            min_val = min(vals)
            max_val = max(vals)

            # Mean aggregate
            summary_metrics.append(
                NormalizedMetric(
                    metric_name=f"{name}_avg",
                    value=round(avg_val, 3),
                    unit=unit,
                    observed_at=now,
                    quality=MetricQuality(
                        status=MetricQualityStatus.ESTIMATED,
                        reason=f"Mean aggregate across {len(vals)} window samples.",
                        quality_flags=["window_aggregated", "mean"],
                    ),
                )
            )
            # Min aggregate
            summary_metrics.append(
                NormalizedMetric(
                    metric_name=f"{name}_min",
                    value=round(min_val, 3),
                    unit=unit,
                    observed_at=now,
                    quality=MetricQuality(
                        status=MetricQualityStatus.ESTIMATED,
                        reason=f"Minimum value across {len(vals)} window samples.",
                        quality_flags=["window_aggregated", "min"],
                    ),
                )
            )
            # Max aggregate
            summary_metrics.append(
                NormalizedMetric(
                    metric_name=f"{name}_max",
                    value=round(max_val, 3),
                    unit=unit,
                    observed_at=now,
                    quality=MetricQuality(
                        status=MetricQualityStatus.ESTIMATED,
                        reason=f"Maximum value across {len(vals)} window samples.",
                        quality_flags=["window_aggregated", "max"],
                    ),
                )
            )

        return NormalizedTelemetry(
            schema_version=first_sample.schema_version,
            sample_id=str(uuid.uuid4()),
            resource=first_sample.resource,
            collected_at=now,
            collection_interval_seconds=self.window_size_seconds,
            metrics=summary_metrics,
        )

    def aggregate_batch(
        self,
        batch: Sequence[NormalizedTelemetry],
    ) -> List[NormalizedTelemetry]:
        """Aggregate a batch of records grouped by resource identifier."""
        if not batch:
            return []

        grouped: Dict[str, List[NormalizedTelemetry]] = collections.defaultdict(list)
        for item in batch:
            grouped[item.resource.resource_id].append(item)

        summaries: List[NormalizedTelemetry] = []
        for _, items in grouped.items():
            if items:
                summaries.append(self._compute_summary(items))

        return summaries

