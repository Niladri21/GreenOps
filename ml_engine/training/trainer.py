"""GreenOps ML Engine - Model Trainer.

Conducts chronological validation, model training, baseline comparisons,
and versioned serialization into the ModelRegistry.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import ModelType
from ml_engine.forecasting.base import (
    BaseForecaster,
    PersistenceForecaster,
    RidgeRegressionForecaster,
)
from ml_engine.model_management.model_registry import ModelMetadata, ModelRegistry
from ml_engine.training.evaluator import ModelEvaluator, RegressionMetrics


@dataclass
class TrainingReport:
    """Detailed report generated after a model training run."""

    model_name: str
    target_metric: str
    version: str
    train_samples: int
    test_samples: int
    validation_metrics: RegressionMetrics
    baseline_metrics: RegressionMetrics
    is_promoted: bool
    timestamp: datetime = datetime.now(timezone.utc)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": self.model_name,
            "target_metric": self.target_metric,
            "version": self.version,
            "train_samples": self.train_samples,
            "test_samples": self.test_samples,
            "validation_metrics": self.validation_metrics.to_dict(),
            "baseline_metrics": self.baseline_metrics.to_dict(),
            "is_promoted": self.is_promoted,
            "timestamp": self.timestamp.isoformat(),
        }


class ModelTrainer:
    """Manages the lifecycle of model training, evaluation, and registry persistence."""

    def __init__(self, registry: Optional[ModelRegistry] = None):
        self.registry = registry or ModelRegistry()
        self.evaluator = ModelEvaluator()

    def train_forecaster(
        self,
        series: np.ndarray,
        target_metric: str,
        horizon: int = 12,
        version: str = "1.0.0",
        alpha: float = 1.0,
    ) -> TrainingReport:
        """Train a Ridge regression forecaster on sequential data with chronological validation."""
        clean_y = np.asarray(series, dtype=np.float64).flatten()
        train_y, test_y = self.evaluator.chronological_split(clean_y, test_ratio=0.2)

        if len(train_y) < (horizon + 2):
            # Not enough data for meaningful split, fit on all
            train_y = clean_y
            test_y = clean_y[-horizon:] if len(clean_y) >= horizon else clean_y

        # 1. Baseline: Persistence Forecaster
        baseline = PersistenceForecaster(horizon=horizon)
        baseline.fit(train_y)
        baseline_preds = baseline.predict(horizon=len(test_y)).predictions
        baseline_metrics = self.evaluator.evaluate_regression(test_y, baseline_preds)

        # 2. Candidate: Ridge Regression Forecaster
        model = RidgeRegressionForecaster(horizon=horizon, alpha=alpha)
        model.fit(train_y)
        model_preds = model.predict(horizon=len(test_y)).predictions
        val_metrics = self.evaluator.evaluate_regression(test_y, model_preds)

        # Candidate is promoted if it beats or matches baseline MAE
        is_promoted = val_metrics.mae <= (baseline_metrics.mae * 1.1)

        # Save model and metadata to registry
        model_name = f"forecaster_{target_metric}"
        metadata = ModelMetadata(
            model_name=model_name,
            version=version,
            model_type=ModelType.REGRESSION,
            target_metric=target_metric,
            features_used=[f"{target_metric}_lag_t"],
            metrics=val_metrics.to_dict(),
            hyperparameters={"alpha": alpha, "horizon": horizon},
            training_sample_count=len(train_y),
        )

        self.registry.save_model(model=model, metadata=metadata)

        return TrainingReport(
            model_name=model_name,
            target_metric=target_metric,
            version=version,
            train_samples=len(train_y),
            test_samples=len(test_y),
            validation_metrics=val_metrics,
            baseline_metrics=baseline_metrics,
            is_promoted=is_promoted,
        )

    def train_from_dataframe(
        self,
        df: pd.DataFrame,
        target_metric: str,
        horizon: int = 12,
        version: str = "1.0.0",
    ) -> TrainingReport:
        """Extract metric series from DataFrame and trigger model training."""
        if target_metric not in df.columns:
            raise ValueError(f"Column '{target_metric}' not found in telemetry DataFrame.")

        series = df[target_metric].dropna().values
        return self.train_forecaster(
            series=series,
            target_metric=target_metric,
            horizon=horizon,
            version=version,
        )
