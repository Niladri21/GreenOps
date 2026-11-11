"""GreenOps Monitoring Metric Processors Subpackage.

Provides pipeline interfaces, carbon and power footprint estimation,
and time-window metric aggregation.
"""

from __future__ import annotations

from monitoring.processors.aggregator import WindowAggregatorProcessor
from monitoring.processors.base import BaseProcessor, ProcessorPipeline
from monitoring.processors.carbon_estimator import CarbonEstimatorProcessor

__all__ = [
    "BaseProcessor",
    "ProcessorPipeline",
    "CarbonEstimatorProcessor",
    "WindowAggregatorProcessor",
]

