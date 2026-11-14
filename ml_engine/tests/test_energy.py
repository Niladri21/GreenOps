"""Tests for power estimation and energy forecasting."""

import pandas as pd
import pytest

from ml_engine.config.ml_config import HardwarePowerProfile
from ml_engine.energy.energy_estimator import EnergyConsumption, EnergyEstimator, PowerReading
from ml_engine.energy.energy_forecaster import EnergyForecaster


def test_energy_estimation_direct_sensor():
    estimator = EnergyEstimator()
    reading = estimator.estimate_power_from_telemetry(
        cpu_utilization_pct=50.0,
        direct_power_watts=145.2,
    )

    assert reading.is_measured is True
    assert reading.power_watts == 145.2
    assert reading.confidence == 1.0
    assert "sensor:" in reading.source


def test_energy_estimation_rapl_energy_uj():
    estimator = EnergyEstimator()
    # 60,000,000 microjoules over 1 second = 60 Watts
    reading = estimator.estimate_power_from_telemetry(
        cpu_utilization_pct=40.0,
        direct_energy_uj=60_000_000.0,
        delta_seconds=1.0,
    )

    assert reading.is_measured is True
    assert round(reading.power_watts, 1) == 60.0
    assert reading.confidence == 0.98


def test_energy_estimation_hardware_model():
    custom_profile = HardwarePowerProfile(
        idle_watts=40.0,
        tdp_watts=150.0,
        pue=1.2,
    )
    estimator = EnergyEstimator(hardware_profile=custom_profile)
    reading = estimator.estimate_power_from_telemetry(
        cpu_utilization_pct=100.0,
        ram_utilization_pct=50.0,
        disk_active_pct=20.0,
    )

    assert reading.is_measured is False
    assert reading.confidence == 0.85
    # Total facility power should include PUE multiplier > 1.0
    assert reading.power_watts > 150.0
    assert reading.pue_overhead_watts > 0.0


def test_kwh_calculation():
    estimator = EnergyEstimator()
    # 500 Watts continuous over 2 hours = 1.0 kWh
    readings = [
        PowerReading(
            power_watts=500.0,
            is_measured=True,
            source="test",
            confidence=1.0,
            cpu_power_watts=350.0,
            memory_power_watts=100.0,
            disk_power_watts=50.0,
            pue_overhead_watts=0.0,
        )
        for _ in range(10)
    ]

    energy = estimator.calculate_energy(readings, duration_hours=2.0)
    assert round(energy.total_kwh, 2) == 1.0
    assert energy.average_power_watts == 500.0
    assert energy.duration_hours == 2.0
    assert energy.is_measured is True


def test_energy_forecaster_from_power_history():
    forecaster = EnergyForecaster(default_horizon_steps=6, step_duration_minutes=10.0)
    history = [100.0, 105.0, 110.0, 115.0, 120.0]
    forecast = forecaster.forecast_from_power_history(history, horizon=6)

    assert forecast.metric_name == "energy_consumption"
    assert len(forecast.predicted_power_watts) == 6
    assert forecast.projected_energy_kwh > 0
    assert forecast.horizon_duration_hours == 1.0  # 6 * 10 min = 60 min = 1 hr


def test_energy_forecaster_dataframe_integration():
    forecaster = EnergyForecaster(default_horizon_steps=4)
    df = pd.DataFrame({
        "cpu_percent": [20.0, 25.0, 30.0, 35.0, 40.0],
        "memory_percent": [50.0, 50.0, 50.0, 50.0, 50.0],
    })
    res = forecaster.forecast_from_telemetry_df(df, horizon=4)

    assert len(res.predicted_power_watts) == 4
    assert res.projected_energy_kwh > 0
