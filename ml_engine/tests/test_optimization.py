"""Tests for intelligent infrastructure optimization recommendation engine."""

import pandas as pd
import pytest

from ml_engine.config.ml_config import OptimizationConfig, RecommendationCategory
from ml_engine.energy.energy_estimator import PowerReading
from ml_engine.forecasting.base import ForecastResult
from ml_engine.optimization.recommendation_engine import (
    OptimizationRecommendation,
    RecommendationEngine,
)


def test_recommendation_underutilized_cpu():
    engine = RecommendationEngine()
    df = pd.DataFrame({"cpu_percent": [5.0, 7.0, 6.5, 4.0, 5.5, 6.0]})
    recs = engine.generate_recommendations(telemetry_df=df, resource_id="srv-01")

    cpu_recs = [r for r in recs if r.category == RecommendationCategory.CPU]
    assert len(cpu_recs) == 1
    rec = cpu_recs[0]
    assert rec.priority == "low"
    assert "Downsize" in rec.suggested_action or "consolidate" in rec.suggested_action
    assert rec.requires_authorization is True
    assert rec.resource_id == "srv-01"


def test_recommendation_saturated_cpu_forecast():
    engine = RecommendationEngine()
    df = pd.DataFrame({"cpu_percent": [75.0, 80.0, 82.0, 85.0]})
    mock_forecast = ForecastResult(
        metric_name="cpu_percent",
        horizon=4,
        predictions=[86.0, 88.0, 91.0, 93.0],
        confidence=0.9,
    )

    recs = engine.generate_recommendations(
        telemetry_df=df,
        forecasts={"cpu_percent": mock_forecast},
    )

    cpu_recs = [r for r in recs if r.category == RecommendationCategory.CPU]
    assert len(cpu_recs) == 1
    assert cpu_recs[0].priority == "high"
    assert "saturation" in cpu_recs[0].problem_detected.lower()


def test_recommendation_memory_pressure():
    engine = RecommendationEngine()
    df = pd.DataFrame({"memory_percent": [88.0, 90.0, 92.0, 96.0]})
    recs = engine.generate_recommendations(telemetry_df=df)

    mem_recs = [r for r in recs if r.category == RecommendationCategory.MEMORY]
    assert len(mem_recs) == 1
    assert mem_recs[0].priority in ["high", "critical"]
    assert "OOM" in mem_recs[0].expected_benefit or "memory" in mem_recs[0].suggested_action.lower()


def test_recommendation_critical_disk():
    engine = RecommendationEngine()
    df = pd.DataFrame({"disk_percent": [91.0, 92.5, 93.0, 94.2]})
    recs = engine.generate_recommendations(telemetry_df=df)

    disk_recs = [r for r in recs if r.category == RecommendationCategory.DISK]
    assert len(disk_recs) == 1
    assert disk_recs[0].priority == "critical"
    assert "storage" in disk_recs[0].problem_detected.lower()


def test_recommendation_energy_inefficiency():
    engine = RecommendationEngine()
    df = pd.DataFrame({"cpu_percent": [5.0, 8.0, 6.0, 7.0, 5.0]})
    # High power draw (150W) with only 6% CPU utilization
    power_readings = [
        PowerReading(
            power_watts=150.0,
            is_measured=True,
            source="sensor",
            confidence=1.0,
            cpu_power_watts=80.0,
            memory_power_watts=40.0,
            disk_power_watts=30.0,
            pue_overhead_watts=0.0,
        )
        for _ in range(5)
    ]

    recs = engine.generate_recommendations(
        telemetry_df=df,
        power_readings=power_readings,
    )

    energy_recs = [r for r in recs if r.category == RecommendationCategory.ENERGY]
    assert len(energy_recs) == 1
    assert energy_recs[0].category == RecommendationCategory.ENERGY
    assert "carbon" in energy_recs[0].expected_benefit.lower()
