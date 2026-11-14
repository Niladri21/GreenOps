"""Tests for resource forecasting models."""

import numpy as np
import pandas as pd
import pytest

from ml_engine.forecasting.base import PersistenceForecaster, RidgeRegressionForecaster
from ml_engine.forecasting.cpu_predictor import CPUPredictor
from ml_engine.forecasting.disk_predictor import DiskPredictor
from ml_engine.forecasting.memory_predictor import MemoryPredictor
from ml_engine.forecasting.network_predictor import NetworkPredictor


def test_persistence_forecaster_with_data():
    forecaster = PersistenceForecaster(horizon=5)
    data = np.array([10.0, 20.0, 30.0, 42.5])
    res = forecaster.fit_predict(data, horizon=5)

    assert len(res.predictions) == 5
    assert all(p == 42.5 for p in res.predictions)
    assert res.confidence == 0.5


def test_persistence_forecaster_insufficient_data():
    forecaster = PersistenceForecaster(horizon=3)
    res = forecaster.fit_predict(np.array([]), horizon=3)

    assert len(res.predictions) == 3
    assert all(p == 0.0 for p in res.predictions)
    assert res.confidence == 0.1


def test_ridge_regression_forecaster():
    forecaster = RidgeRegressionForecaster(horizon=4, alpha=0.5)
    # Linear upward trend
    data = np.array([10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0])
    res = forecaster.fit_predict(data, horizon=4)

    assert len(res.predictions) == 4
    # Predictions should continue increasing
    assert res.predictions[0] > 40.0
    assert len(res.lower_bounds) == 4
    assert len(res.upper_bounds) == 4
    assert res.upper_bounds[0] >= res.predictions[0]
    assert res.lower_bounds[0] <= res.predictions[0]


def test_cpu_predictor_trend_and_exhaustion():
    predictor = CPUPredictor(default_horizon=6)
    # Steadily increasing CPU load
    df = pd.DataFrame({"cpu_percent": [30.0, 40.0, 50.0, 60.0, 70.0, 80.0]})
    res = predictor.predict(df, horizon=6)

    assert res.metric_name == "cpu_percent"
    assert len(res.predictions) == 6
    assert res.predictions[-1] > 80.0
    # Peak projection and velocity slope should be recorded in evidence
    assert res.evidence["velocity_slope"] > 0
    assert res.evidence["high_pressure_risk"] is True


def test_cpu_predictor_insufficient_data():
    predictor = CPUPredictor(default_horizon=4)
    df = pd.DataFrame()
    res = predictor.predict(df, horizon=4)

    assert len(res.predictions) == 4
    assert res.confidence < 0.5


def test_memory_predictor_growth():
    predictor = MemoryPredictor(default_horizon=5)
    df = pd.DataFrame({"memory_percent": [50.0, 55.0, 60.0, 65.0, 70.0, 75.0]})
    res = predictor.predict(df, horizon=5)

    assert res.metric_name == "memory_percent"
    assert len(res.predictions) == 5
    assert res.evidence["growth_trend"] == "increasing"
    assert "hours_to_exhaustion" in res.evidence


def test_disk_predictor_days_to_critical():
    predictor = DiskPredictor(default_horizon=5)
    df = pd.DataFrame({"disk_percent": [80.0, 81.0, 82.0, 83.0, 84.0, 85.0]})
    res = predictor.predict(df, horizon=5)

    assert res.metric_name == "disk_percent"
    assert len(res.predictions) == 5
    assert "days_to_critical" in res.evidence
    assert res.evidence["days_to_critical"] is not None


def test_network_predictor_dual_channels():
    predictor = NetworkPredictor(default_horizon=4)
    df = pd.DataFrame({
        "network_rx_bytes_sec": [1000.0, 2000.0, 3000.0, 4000.0],
        "network_tx_bytes_sec": [500.0, 1000.0, 1500.0, 2000.0],
    })
    res_dict = predictor.predict(df, horizon=4)

    assert "rx_throughput" in res_dict
    assert "tx_throughput" in res_dict
    assert len(res_dict["rx_throughput"].predictions) == 4
    assert len(res_dict["tx_throughput"].predictions) == 4
