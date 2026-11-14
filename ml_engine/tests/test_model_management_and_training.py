"""Tests for ModelRegistry, ModelEvaluator, and ModelTrainer."""

import os
import shutil
import tempfile
import numpy as np
import pytest

from ml_engine.config.ml_config import ModelType
from ml_engine.forecasting.base import PersistenceForecaster, RidgeRegressionForecaster
from ml_engine.model_management.model_registry import ModelMetadata, ModelRegistry
from ml_engine.training.evaluator import ModelEvaluator
from ml_engine.training.trainer import ModelTrainer


@pytest.fixture
def temp_registry_dir():
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_model_registry_save_load_integrity(temp_registry_dir):
    registry = ModelRegistry(registry_dir=temp_registry_dir)
    forecaster = RidgeRegressionForecaster(horizon=5, alpha=1.0)
    data = np.array([10.0, 20.0, 30.0, 40.0, 50.0])
    forecaster.fit(data)

    metadata = ModelMetadata(
        model_name="test_cpu_ridge",
        version="1.0.0",
        model_type=ModelType.REGRESSION,
        target_metric="cpu_percent",
        features_used=["cpu_percent_lag"],
        metrics={"mae": 1.25, "rmse": 1.8},
    )

    path = registry.save_model(forecaster, metadata)
    assert os.path.exists(path)

    # Reload model
    loaded_model, loaded_meta = registry.load_model("test_cpu_ridge", version="1.0.0")
    assert loaded_meta.model_name == "test_cpu_ridge"
    assert loaded_meta.version == "1.0.0"
    assert loaded_meta.metrics["mae"] == 1.25

    # Test inference on reloaded model
    preds = loaded_model.predict(horizon=3).predictions
    assert len(preds) == 3


def test_model_evaluator_regression_metrics():
    evaluator = ModelEvaluator()
    y_true = np.array([10.0, 20.0, 30.0, 40.0])
    y_pred = np.array([11.0, 19.0, 32.0, 38.0])

    metrics = evaluator.evaluate_regression(y_true, y_pred)
    # Errors: [1, -1, 2, -2] -> MAE = (1 + 1 + 2 + 2) / 4 = 1.5
    assert metrics.mae == 1.5
    # MSE = (1 + 1 + 4 + 4) / 4 = 2.5
    assert metrics.mse == 2.5
    assert round(metrics.rmse, 3) == round(np.sqrt(2.5), 3)
    assert metrics.r2 > 0.9  # Strong positive correlation


def test_model_evaluator_classification_metrics():
    evaluator = ModelEvaluator()
    y_true = [1, 0, 1, 1, 0, 0]
    y_pred = [1, 0, 1, 0, 0, 1]

    metrics = evaluator.evaluate_anomaly_detection(y_true, y_pred)
    assert metrics.sample_count == 6
    # TP: 2, FP: 1, FN: 1, TN: 2
    # Precision: 2 / 3 = 0.6667
    assert round(metrics.precision, 2) == 0.67
    # Recall: 2 / 3 = 0.6667
    assert round(metrics.recall, 2) == 0.67
    assert round(metrics.f1_score, 2) == 0.67


def test_chronological_split_no_data_leakage():
    evaluator = ModelEvaluator()
    data = np.arange(100)
    train, test = evaluator.chronological_split(data, test_ratio=0.2)

    assert len(train) == 80
    assert len(test) == 20
    # Crucial time-series rule: every training sample must strictly precede testing samples
    assert max(train) < min(test)


def test_model_trainer_end_to_end(temp_registry_dir):
    registry = ModelRegistry(registry_dir=temp_registry_dir)
    trainer = ModelTrainer(registry=registry)

    # 50 step time-series with gentle upward slope
    series = np.linspace(10.0, 60.0, 50) + np.random.normal(0, 0.5, 50)
    report = trainer.train_forecaster(
        series=series,
        target_metric="cpu_percent",
        horizon=6,
        version="2.1.0",
    )

    assert report.model_name == "forecaster_cpu_percent"
    assert report.target_metric == "cpu_percent"
    assert report.validation_metrics.mae is not None
    assert report.train_samples > report.test_samples

    # Verify model is available in registry
    models = registry.list_models()
    assert any(m["model_name"] == "forecaster_cpu_percent" for m in models)
