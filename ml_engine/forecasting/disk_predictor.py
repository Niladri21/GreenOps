"""Disk capacity forecasting, growth rates, and critical exhaustion analysis."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import ForecastingConfig
from ml_engine.forecasting.base import BaseForecaster, ForecastResult, RidgeRegressionForecaster

logger = logging.getLogger("greenops.ml_engine.forecasting.disk")


class DiskPredictor:
    """Forecasts storage utilization and computes days to critical storage threshold."""

    def __init__(
        self,
        model: Optional[BaseForecaster] = None,
        config: Optional[ForecastingConfig] = None,
        default_horizon: int = 12,
        model_version: str = "disk-v1.0.0",
    ) -> None:
        self.config = config or ForecastingConfig()
        self.default_horizon = int(default_horizon)
        self.model = model or RidgeRegressionForecaster(alpha=5.0, horizon=self.default_horizon)
        self.model_version = model_version
        self.is_fitted: bool = False

    def fit(self, X: pd.DataFrame, y: pd.Series) -> DiskPredictor:
        self.model.fit(X, y)
        self.is_fitted = True
        return self

    def forecast_from_history(
        self,
        series: Sequence[float],
        resource_id: str = "node",
        horizon_minutes: int = 60,
        horizon: Optional[int] = None,
        total_disk_gb: Optional[float] = None,
    ) -> ForecastResult:
        h = horizon or self.default_horizon
        clean_vals = [float(v) for v in series if v is not None and not np.isnan(v)]
        if len(clean_vals) < self.config.min_history_samples:
            curr = clean_vals[-1] if clean_vals else 0.0
            return ForecastResult(
                resource_id=resource_id,
                metric_name="disk_percent",
                current_value=curr,
                predicted_value=curr,
                delta=0.0,
                horizon_minutes=horizon_minutes,
                horizon=h,
                predictions=[curr] * h,
                lower_bounds=[curr] * h,
                upper_bounds=[curr] * h,
                model_version=self.model_version,
                confidence_score=0.40,
                trend_direction="insufficient_data",
                evidence={"days_to_critical": None, "growth_velocity_pct_per_day": 0.0},
                metadata={"reason": "insufficient_history"},
            )

        curr = clean_vals[-1]
        recent = clean_vals[-min(len(clean_vals), 10):]
        x_steps = np.arange(len(recent))
        slope, _ = np.polyfit(x_steps, recent, 1)

        preds = []
        for step in range(1, h + 1):
            projected = curr + (slope * step)
            preds.append(float(np.clip(projected, 0.0, 100.0)))

        delta = preds[-1] - curr
        trend = "increasing" if delta > 0.1 else ("decreasing" if delta < -0.1 else "stable")

        # Assume 1 step = 5 minutes -> 288 steps/day
        steps_per_day = 288.0
        daily_growth = slope * steps_per_day
        days_to_critical: Optional[float] = None
        if daily_growth > 0.01 and curr < 90.0:
            remaining_headroom = 90.0 - curr
            days_to_critical = round(remaining_headroom / daily_growth, 1)
        elif curr >= 90.0:
            days_to_critical = 0.0

        return ForecastResult(
            resource_id=resource_id,
            metric_name="disk_percent",
            current_value=curr,
            predicted_value=preds[-1],
            delta=delta,
            horizon_minutes=horizon_minutes,
            horizon=h,
            predictions=preds,
            lower_bounds=[max(0.0, p - 1.0) for p in preds],
            upper_bounds=[min(100.0, p + 1.0) for p in preds],
            model_version=self.model_version,
            confidence_score=0.95,
            trend_direction=trend,
            evidence={
                "days_to_critical": days_to_critical,
                "growth_velocity_pct_per_day": round(daily_growth, 3),
            },
        )

    def predict(
        self,
        data: Any,
        horizon: Optional[int] = None,
        resource_id: str = "node",
    ) -> ForecastResult:
        series = []
        if isinstance(data, pd.DataFrame):
            col = next((c for c in ["disk_percent", "disk_utilization", "disk_usage"] if c in data.columns), None)
            if col and not data[col].empty:
                series = data[col].dropna().tolist()
        elif isinstance(data, pd.Series):
            series = data.dropna().tolist()
        elif isinstance(data, (list, tuple, np.ndarray)):
            series = list(data)

        return self.forecast_from_history(series, resource_id=resource_id, horizon=horizon)
