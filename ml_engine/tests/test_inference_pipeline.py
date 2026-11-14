"""Tests for unified GreenOpsMLEngine inference pipeline."""

import time
import numpy as np
import pandas as pd
import pytest

from ml_engine.inference.inference_engine import GreenOpsMLEngine, InferenceOutput


def test_inference_pipeline_with_dataframe():
    engine = GreenOpsMLEngine()
    # 20 samples of typical telemetry
    df = pd.DataFrame({
        "cpu_percent": [25.0, 26.0, 24.5, 27.0, 28.0] * 4,
        "memory_percent": [55.0, 56.0, 55.5, 57.0, 58.0] * 4,
        "disk_percent": [70.0, 70.1, 70.2, 70.3, 70.4] * 4,
        "network_rx_bytes_sec": [10000.0] * 20,
        "network_tx_bytes_sec": [5000.0] * 20,
    })

    output: InferenceOutput = engine.predict(df, resource_id="prod-app-01", horizon=6)

    assert output.resource_id == "prod-app-01"
    assert output.system_status in ["HEALTHY", "WARNING"]
    assert output.latency_ms < 50.0  # Ultra-fast inference requirement

    # Check forecast shapes
    assert len(output.cpu_forecast["predictions"]) == 6
    assert len(output.memory_forecast["predictions"]) == 6
    assert len(output.disk_forecast["predictions"]) == 6

    # Check energy fields
    assert "power_watts" in output.energy_status
    assert output.energy_forecast["projected_energy_kwh"] > 0

    # Ensure output serializes to JSON-compatible dictionary
    out_dict = output.to_dict()
    assert out_dict["resource_id"] == "prod-app-01"
    assert "forecasts" in out_dict


def test_inference_pipeline_single_sample_dict():
    engine = GreenOpsMLEngine()
    sample = {
        "cpu_percent": 45.0,
        "memory_percent": 60.0,
        "disk_percent": 80.0,
    }

    output = engine.predict(sample, resource_id="single-node")
    assert output.resource_id == "single-node"
    assert len(output.cpu_forecast["predictions"]) > 0
    assert output.latency_ms < 50.0


def test_inference_pipeline_missing_features_graceful():
    engine = GreenOpsMLEngine()
    # Telemetry with completely missing disk and network
    sparse_data = pd.DataFrame({
        "cpu_percent": [15.0, 16.0, 17.0],
    })

    output = engine.predict(sparse_data)
    # Should not crash, should deliver fallback predictions with lower confidence
    assert output.cpu_forecast is not None
    assert output.disk_forecast is not None
    assert output.system_status is not None


def test_inference_pipeline_critical_anomaly_and_recommendation():
    engine = GreenOpsMLEngine()
    # Baseline history followed by saturated CPU spike
    history = [20.0] * 20
    history.append(99.5)
    df = pd.DataFrame({
        "cpu_percent": history,
        "memory_percent": [96.0] * 21,  # Critical memory
    })

    output = engine.predict(df)
    assert output.system_status == "CRITICAL"
    assert len(output.anomalies) > 0
    assert any(a["metric_name"] == "cpu_percent" for a in output.anomalies)
    assert len(output.recommendations) > 0


def test_inference_with_mock_prepared_ml_dataset():
    """Verify integration with Prompt 3 PreparedMLDataset contract."""

    class MockPreparedMLDataset:
        def __init__(self):
            self.features = np.array([[20.0, 50.0], [25.0, 55.0], [30.0, 60.0]])
            self.feature_names = ["cpu_percent", "memory_percent"]

        def to_dataframe(self):
            return pd.DataFrame(self.features, columns=self.feature_names)

    engine = GreenOpsMLEngine()
    mock_dataset = MockPreparedMLDataset()
    output = engine.predict(mock_dataset, resource_id="prompt3-dataset-test")

    assert output.resource_id == "prompt3-dataset-test"
    assert len(output.cpu_forecast["predictions"]) > 0
    assert output.energy_status["power_watts"] > 0
