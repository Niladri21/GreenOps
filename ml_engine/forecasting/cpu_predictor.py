"""CPU utilization forecasting, peak prediction, and load trend analysis."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import ForecastingConfig
from ml_engine.forecasting.base import BaseForecaster, ForecastResult, RidgeRegressionForecaster

logger = logging.getLogger("greenops.ml_engine.forecasting.cpu")


class CPUPredictor:
    """Predicts future CPU utilization, peak demand, and load trends."""

    def __init__(
        self,
        model: Optional[BaseForecaster] = None,
        config: Optional[ForecastingConfig] = None,
        default_horizon: int = 12,
        model_version: str = "cpu-v1.0.0",
    ) -> None:
        self.config = config or ForecastingConfig()
        self.default_horizon = int(default_horizon)
        self.model = model or RidgeRegressionForecaster(alpha=1.0, horizon=self.default_horizon)
        self.model_version = model_version
        self.is_fitted: bool = False

    def fit(self, X: pd.DataFrame, y: pd.Series) -> CPUPredictor:
        """Train CPU forecasting model on feature matrix X and target y."""
        self.model.fit(X, y)
        self.is_fitted = True
        return self

    def forecast_from_history(
        self,
        series: Sequence[float],
        resource_id: str = "node",
        horizon_minutes: int = 15,
        horizon: Optional[int] = None,
    ) -> ForecastResult:
        """Generate CPU forecast directly from recent historical utilization observations."""
        h = horizon or self.default_horizon
        clean_vals = [float(v) for v in series if v is not None and not np.isnan(v)]
        if len(clean_vals) < self.config.min_history_samples:
            curr = clean_vals[-1] if clean_vals else 0.0
            return ForecastResult(
                resource_id=resource_id,
                metric_name="cpu_percent",
                current_value=curr,
                predicted_value=curr,
                delta=0.0,
                horizon_minutes=horizon_minutes,
                horizon=h,
                predictions=[curr] * h,
                lower_bounds=[curr * 0.9] * h,
                upper_bounds=[curr * 1.1] * h,
                model_version=self.model_version,
                confidence_score=0.40,
                trend_direction="insufficient_data",
                evidence={"velocity_slope": 0.0, "high_pressure_risk": False},
                metadata={"reason": "insufficient_history"},
            )

        curr = clean_vals[-1]
        recent = clean_vals[-min(len(clean_vals), 8):]
        x_steps = np.arange(len(recent))
        slope, _ = np.polyfit(x_steps, recent, 1)

        preds = []
        for step in range(1, h + 1):
            projected = curr + (slope * step)
            preds.append(float(np.clip(projected, 0.0, 100.0)))

        delta = preds[-1] - curr
        trend = "increasing" if delta > 2.0 else ("decreasing" if delta < -2.0 else "stable")
        peak_forecast = float(min(100.0, max(clean_vals[-5:]) + max(0.0, delta * 0.5)))
        high_pressure_risk = preds[-1] >= 85.0 or peak_forecast >= 85.0

        return ForecastResult(
            resource_id=resource_id,
            metric_name="cpu_percent",
            current_value=curr,
            predicted_value=preds[-1],
            delta=delta,
            horizon_minutes=horizon_minutes,
            horizon=h,
            predictions=preds,
            lower_bounds=[max(0.0, p - 3.0) for p in preds],
            upper_bounds=[min(100.0, p + 3.0) for p in preds],
            model_version=self.model_version,
            confidence_score=0.90,
            trend_direction=trend,
            evidence={
                "velocity_slope": round(float(slope), 4),
                "projected_peak": round(peak_forecast, 2),
                "high_pressure_risk": high_pressure_risk,
            },
        )

    def predict(
        self,
        data: Any,
        horizon: Optional[int] = None,
        resource_id: str = "node",
    ) -> ForecastResult:
        """Unified predict accepting DataFrame, Series, or list."""
        series = []
        if isinstance(data, pd.DataFrame):
            col = next((c for c in ["cpu_percent", "cpu_utilization", "cpu_utilization_percent"] if c in data.columns), None)
            if col and not data[col].empty:
                series = data[col].dropna().tolist()
        elif isinstance(data, pd.Series):
            series = data.dropna().tolist()
        elif isinstance(data, (list, tuple, np.ndarray)):
            series = list(data)

        return self.forecast_from_history(series, resource_id=resource_id, horizon=horizon)
