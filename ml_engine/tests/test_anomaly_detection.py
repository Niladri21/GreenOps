"""Tests for anomaly detection and scoring."""

import numpy as np
import pandas as pd
import pytest

from ml_engine.anomaly_detection.anomaly_detector import (
    IsolationForestDetector,
    MultiMetricAnomalyDetector,
    RollingZScoreDetector,
)
from ml_engine.anomaly_detection.anomaly_scoring import AnomalyRecord, classify_severity
from ml_engine.config.ml_config import AnomalyDetectionConfig, AnomalySeverity


def test_classify_severity():
    assert classify_severity(0.4) == AnomalySeverity.NORMAL
    assert classify_severity(0.65) == AnomalySeverity.LOW
    assert classify_severity(0.80) == AnomalySeverity.MEDIUM
    assert classify_severity(0.92) == AnomalySeverity.HIGH
    assert classify_severity(0.98) == AnomalySeverity.CRITICAL


def test_rolling_z_score_detector_normal():
    detector = RollingZScoreDetector(window_size=10, z_threshold=3.0)
    history = [50.0 + np.random.normal(0, 1) for _ in range(20)]
    score, bounds, z = detector.score(50.5, history, "cpu_percent")

    # Normal value within baseline variance should have low score
    assert score < 0.6
    assert bounds[0] <= 50.5 <= bounds[1]


def test_rolling_z_score_detector_spike():
    detector = RollingZScoreDetector(window_size=15, z_threshold=3.0)
    history = [20.0 + np.random.normal(0, 0.5) for _ in range(20)]
    # Extreme spike to 95%
    score, bounds, z = detector.score(95.0, history, "cpu_percent")

    assert score > 0.65
    assert z > 3.0
    assert 95.0 > bounds[1]


def test_isolation_forest_detector_scoring():
    iforest = IsolationForestDetector(n_trees=25, sub_sample_size=64)
    # Generate cluster of normal points around (10, 10)
    normal_data = np.random.normal(10.0, 1.0, size=(100, 2))
    iforest.fit(normal_data)

    normal_point = np.array([10.2, 9.8])
    anomalous_point = np.array([100.0, 100.0])

    normal_score = iforest.score_sample(normal_point)
    anomaly_score = iforest.score_sample(anomalous_point)

    assert anomaly_score > normal_score
    assert anomaly_score > 0.6


def test_multimetric_anomaly_detector_synthetic_spike():
    detector = MultiMetricAnomalyDetector()
    history_df = pd.DataFrame({
        "cpu_percent": [20.0, 21.0, 19.5, 20.5, 20.0, 21.2] * 5,
        "memory_percent": [40.0, 40.5, 40.2, 40.1, 40.4, 40.3] * 5,
    })
    detector.fit(history_df)

    # Current sample with sudden CPU spike to 99.0%
    sample = {"cpu_percent": 99.0, "memory_percent": 41.0}
    anomalies = detector.evaluate_sample(sample, history_df=history_df, resource_id="node-1")

    assert len(anomalies) > 0
    cpu_anomaly = next((a for a in anomalies if a.metric_name == "cpu_percent"), None)
    assert cpu_anomaly is not None
    assert cpu_anomaly.severity in [AnomalySeverity.HIGH, AnomalySeverity.CRITICAL]
    assert cpu_anomaly.resource_id == "node-1"
    assert "cpu_percent" in cpu_anomaly.explanation


def test_multimetric_anomaly_detector_normal_conditions():
    detector = MultiMetricAnomalyDetector()
    history_df = pd.DataFrame({
        "cpu_percent": [30.0, 31.0, 29.5, 30.5, 30.0],
        "memory_percent": [50.0, 50.5, 50.2, 50.1, 50.4],
    })

    # Sample strictly in-line with history
    sample = {"cpu_percent": 30.2, "memory_percent": 50.3}
    anomalies = detector.evaluate_sample(sample, history_df=history_df)

    assert len(anomalies) == 0
