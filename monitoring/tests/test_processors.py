"""Unit and Integration Tests for GreenOps Metric Processors.

Tests:
1. BaseProcessor and ProcessorPipeline chaining and error containment.
2. CarbonEstimatorProcessor power, energy, and emissions calculation across regions.
3. CarbonEstimatorProcessor enrichment of NormalizedTelemetry.
4. WindowAggregatorProcessor rolling and batch aggregation (avg, min, max).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from monitoring.formatters.telemetry import (
    MetricQuality,
    MetricQualityStatus,
    NormalizedMetric,
    NormalizedTelemetry,
    ResourceIdentity,
)
from monitoring.processors.aggregator import WindowAggregatorProcessor
from monitoring.processors.base import BaseProcessor, ProcessorPipeline
from monitoring.processors.carbon_estimator import (
    DEFAULT_GRID_CARBON_INTENSITY,
    CarbonEstimatorProcessor,
)


def _create_sample_telemetry(
    resource_id: str = "srv-test-01",
    cpu_percent: float = 50.0,
    cores: int = 4,
    region: str = "ap-south-1",
    source: str = "cloud",
    interval: int = 60,
) -> NormalizedTelemetry:
    """Helper to generate a valid NormalizedTelemetry instance."""
    now = datetime.now(timezone.utc)
    res = ResourceIdentity(
        resource_id=resource_id,
        resource_type="ec2_instance",
        source=source,
        provider="aws" if source == "cloud" else "local",
        resource_name=f"node-{resource_id}",
        region=region,
    )
    m_cpu = NormalizedMetric(
        metric_name="cpu_utilization_percent",
        value=cpu_percent,
        unit="percent",
        observed_at=now,
        quality=MetricQuality(status=MetricQualityStatus.VALID),
    )
    m_cores = NormalizedMetric(
        metric_name="cpu_logical_cores",
        value=float(cores),
        unit="cores",
        observed_at=now,
        quality=MetricQuality(status=MetricQualityStatus.VALID),
    )
    return NormalizedTelemetry(
        resource=res,
        collected_at=now,
        collection_interval_seconds=interval,
        metrics=[m_cpu, m_cores],
    )


class TestProcessorPipeline:
    """Tests for ProcessorPipeline and BaseProcessor."""

    def test_pipeline_chaining_and_order(self) -> None:
        """Pipeline executes stages sequentially."""
        records: list[str] = []

        class StageA(BaseProcessor):
            def process(self, telemetry):
                records.append("StageA")
                return telemetry

        class StageB(BaseProcessor):
            def process(self, telemetry):
                records.append("StageB")
                return telemetry

        pipe = ProcessorPipeline([StageA(), StageB()])
        item = _create_sample_telemetry()
        res = pipe.execute(item)

        assert res is not None
        assert records == ["StageA", "StageB"]

    def test_pipeline_disabled_stage_skipped(self) -> None:
        """Disabled processor stages are skipped."""
        records: list[str] = []

        class StageDisabled(BaseProcessor):
            def process(self, telemetry):
                records.append("Disabled")
                return telemetry

        pipe = ProcessorPipeline([StageDisabled(enabled=False)])
        item = _create_sample_telemetry()
        pipe.execute(item)
        assert len(records) == 0

    def test_pipeline_error_isolation(self) -> None:
        """Failing stage logs error without dropping the record."""
        class FailingStage(BaseProcessor):
            def process(self, telemetry):
                raise RuntimeError("Explosion")

        pipe = ProcessorPipeline([FailingStage()])
        item = _create_sample_telemetry()
        res = pipe.execute(item)
        assert res is not None  # Fail-safe returns original item


class TestCarbonEstimatorProcessor:
    """Tests for CarbonEstimatorProcessor."""

    def test_power_and_carbon_calculation_known_region(self) -> None:
        """Computes power (W), energy (kWh), and carbon (gCO2e) for Mumbai (ap-south-1)."""
        estimator = CarbonEstimatorProcessor(
            idle_watts_per_core=3.5,
            max_watts_per_core=18.0,
            cloud_pue=1.15,
        )

        # 50% CPU, 4 cores, 60 seconds
        # Power per core: 3.5 + (18.0 - 3.5) * 0.5 = 3.5 + 7.25 = 10.75 W
        # Total power: 10.75 * 4 = 43.0 W
        # Energy: 43.0 * 60 / 3,600,000 = 0.0007166... kWh
        # Grid factor for ap-south-1: 708.0 gCO2e/kWh
        # Carbon: 0.0007166 * 1.15 (PUE) * 708.0 = ~0.5835 gCO2e
        metrics = estimator.compute_metrics(
            cpu_util_percent=50.0,
            cores=4,
            interval_seconds=60,
            region="ap-south-1",
            source="cloud",
        )

        assert metrics["power_watts"] == pytest.approx(43.0, abs=0.01)
        assert metrics["energy_kwh"] == pytest.approx(0.000717, abs=0.00001)
        assert metrics["carbon_emissions_grams"] == pytest.approx(0.5835, abs=0.01)

    def test_low_carbon_region_contrast(self) -> None:
        """Clean energy regions (us-west-2, eu-west-3) emit significantly less carbon."""
        estimator = CarbonEstimatorProcessor()

        mumbai = estimator.compute_metrics(50.0, 4, 60, region="ap-south-1", source="cloud")
        oregon = estimator.compute_metrics(50.0, 4, 60, region="us-west-2", source="cloud")

        assert oregon["power_watts"] == mumbai["power_watts"]  # Same physical power
        # Oregon has cleaner grid (~195 vs 708) -> ~3.6x lower emissions
        assert oregon["carbon_emissions_grams"] < mumbai["carbon_emissions_grams"]

    def test_missing_cpu_preserves_none(self) -> None:
        """When CPU utilization is None, power and carbon metrics return None without fabrication."""
        estimator = CarbonEstimatorProcessor()
        metrics = estimator.compute_metrics(None, 4, 60)
        assert metrics["power_watts"] is None
        assert metrics["energy_kwh"] is None
        assert metrics["carbon_emissions_grams"] is None

    def test_process_enriches_normalized_telemetry(self) -> None:
        """Process stage appends power, energy, and emissions NormalizedMetric instances."""
        estimator = CarbonEstimatorProcessor()
        telemetry = _create_sample_telemetry(cpu_percent=40.0, cores=8, region="us-east-1")

        enriched = estimator.process(telemetry)
        assert isinstance(enriched, NormalizedTelemetry)

        p_m = enriched.get_metric("power_consumption_watts")
        assert p_m is not None
        assert p_m.unit == "watts"
        assert p_m.quality.status == MetricQualityStatus.ESTIMATED
        assert "carbon_estimated" in p_m.quality.quality_flags

        c_m = enriched.get_metric("carbon_emissions_grams")
        assert c_m is not None
        assert c_m.unit == "grams_co2e"
        assert c_m.value is not None


class TestWindowAggregatorProcessor:
    """Tests for WindowAggregatorProcessor."""

    def test_batch_aggregation_summary(self) -> None:
        """Aggregates a batch of samples into mean, min, max summary metrics."""
        aggregator = WindowAggregatorProcessor(window_size_seconds=300)

        # Create 3 samples: CPU 20%, 40%, 60%
        s1 = _create_sample_telemetry(cpu_percent=20.0)
        s2 = _create_sample_telemetry(cpu_percent=40.0)
        s3 = _create_sample_telemetry(cpu_percent=60.0)

        summaries = aggregator.aggregate_batch([s1, s2, s3])
        assert len(summaries) == 1
        summary = summaries[0]

        # Check CPU averages, min, max
        avg_m = summary.get_metric("cpu_utilization_percent_avg")
        assert avg_m is not None
        assert avg_m.value == pytest.approx(40.0)  # (20 + 40 + 60) / 3

        min_m = summary.get_metric("cpu_utilization_percent_min")
        assert min_m is not None
        assert min_m.value == pytest.approx(20.0)

        max_m = summary.get_metric("cpu_utilization_percent_max")
        assert max_m is not None
        assert max_m.value == pytest.approx(60.0)

