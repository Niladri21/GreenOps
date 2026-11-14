"""Memory consumption forecasting, growth rates, and exhaustion horizon analysis."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import ForecastingConfig
from ml_engine.forecasting.base import BaseForecaster, ForecastResult, RidgeRegressionForecaster

logger = logging.getLogger("greenops.ml_engine.forecasting.memory")


class MemoryPredictor:
    """Predicts future RAM utilization, memory pressure, and exhaustion timelines."""

    def __init__(
        self,
        model: Optional[BaseForecaster] = None,
        config: Optional[ForecastingConfig] = None,
        default_horizon: int = 12,
        model_version: str = "ram-v1.0.0",
    ) -> None:
        self.config = config or ForecastingConfig()
        self.default_horizon = int(default_horizon)
        self.model = model or RidgeRegressionForecaster(alpha=2.0, horizon=self.default_horizon)
        self.model_version = model_version
        self.is_fitted: bool = False

    def fit(self, X: pd.DataFrame, y: pd.Series) -> MemoryPredictor:
        self.model.fit(X, y)
        self.is_fitted = True
        return self

    def forecast_from_history(
        self,
        series: Sequence[float],
        resource_id: str = "node",
        horizon_minutes: int = 15,
        horizon: Optional[int] = None,
        total_ram_gb: Optional[float] = None,
    ) -> ForecastResult:
        h = horizon or self.default_horizon
        clean_vals = [float(v) for v in series if v is not None and not np.isnan(v)]
        if len(clean_vals) < self.config.min_history_samples:
            curr = clean_vals[-1] if clean_vals else 0.0
            return ForecastResult(
                resource_id=resource_id,
                metric_name="memory_percent",
                current_value=curr,
                predicted_value=curr,
                delta=0.0,
                horizon_minutes=horizon_minutes,
                horizon=h,
                predictions=[curr] * h,
                lower_bounds=[curr * 0.95] * h,
                upper_bounds=[curr * 1.05] * h,
                model_version=self.model_version,
                confidence_score=0.40,
                trend_direction="insufficient_data",
                evidence={"growth_trend": "stable", "hours_to_exhaustion": None},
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
        trend = "increasing" if delta > 0.5 else ("decreasing" if delta < -0.5 else "stable")

        # Hours to 95% exhaustion
        hours_to_exhaustion: Optional[float] = None
        if slope > 0.05 and curr < 95.0:
            remaining_headroom = 95.0 - curr
            # Assuming ~1 min per step
            steps_needed = remaining_headroom / slope
            hours_to_exhaustion = round(steps_needed / 60.0, 2)

        return ForecastResult(
            resource_id=resource_id,
            metric_name="memory_percent",
            current_value=curr,
            predicted_value=preds[-1],
            delta=delta,
            horizon_minutes=horizon_minutes,
            horizon=h,
            predictions=preds,
            lower_bounds=[max(0.0, p - 2.0) for p in preds],
            upper_bounds=[min(100.0, p + 2.0) for p in preds],
            model_version=self.model_version,
            confidence_score=0.92,
            trend_direction=trend,
            evidence={
                "growth_trend": trend,
                "velocity_slope": round(float(slope), 4),
                "hours_to_exhaustion": hours_to_exhaustion,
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
            col = next((c for c in ["memory_percent", "memory_utilization", "ram_percent"] if c in data.columns), None)
            if col and not data[col].empty:
                series = data[col].dropna().tolist()
        elif isinstance(data, pd.Series):
            series = data.dropna().tolist()
        elif isinstance(data, (list, tuple, np.ndarray)):
            series = list(data)

        return self.forecast_from_history(series, resource_id=resource_id, horizon=horizon)
