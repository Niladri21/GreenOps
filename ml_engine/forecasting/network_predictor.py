"""Network throughput forecasting and bandwidth trend analysis."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Union
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import ForecastingConfig
from ml_engine.forecasting.base import BaseForecaster, ForecastResult, RidgeRegressionForecaster

logger = logging.getLogger("greenops.ml_engine.forecasting.network")


class NetworkPredictor:
    """Forecasts inbound and outbound network throughput and evaluates bandwidth risk."""

    def __init__(
        self,
        model: Optional[BaseForecaster] = None,
        config: Optional[ForecastingConfig] = None,
        default_horizon: int = 12,
        model_version: str = "net-v1.0.0",
    ) -> None:
        self.config = config or ForecastingConfig()
        self.default_horizon = int(default_horizon)
        self.model = model or RidgeRegressionForecaster(alpha=1.0, horizon=self.default_horizon)
        self.model_version = model_version
        self.is_fitted: bool = False

    def forecast_channel(
        self,
        series: Sequence[float],
        metric_name: str,
        resource_id: str = "node",
        horizon: Optional[int] = None,
    ) -> ForecastResult:
        h = horizon or self.default_horizon
        clean_vals = [float(v) for v in series if v is not None and not np.isnan(v)]
        if len(clean_vals) < self.config.min_history_samples:
            curr = clean_vals[-1] if clean_vals else 0.0
            return ForecastResult(
                resource_id=resource_id,
                metric_name=metric_name,
                current_value=curr,
                predicted_value=curr,
                delta=0.0,
                horizon=h,
                predictions=[curr] * h,
                lower_bounds=[curr] * h,
                upper_bounds=[curr] * h,
                confidence_score=0.40,
                trend_direction="insufficient_data",
            )

        curr = clean_vals[-1]
        recent = clean_vals[-min(len(clean_vals), 8):]
        x_steps = np.arange(len(recent))
        slope, _ = np.polyfit(x_steps, recent, 1)

        preds = [max(0.0, curr + (slope * step)) for step in range(1, h + 1)]
        delta = preds[-1] - curr
        trend = "increasing" if delta > 100.0 else ("decreasing" if delta < -100.0 else "stable")

        return ForecastResult(
            resource_id=resource_id,
            metric_name=metric_name,
            current_value=curr,
            predicted_value=preds[-1],
            delta=delta,
            horizon=h,
            predictions=preds,
            lower_bounds=[max(0.0, p * 0.9) for p in preds],
            upper_bounds=[p * 1.1 for p in preds],
            confidence_score=0.88,
            trend_direction=trend,
        )

    def predict(
        self,
        data: Any,
        horizon: Optional[int] = None,
        resource_id: str = "node",
    ) -> Dict[str, ForecastResult]:
        h = horizon or self.default_horizon
        rx_series = []
        tx_series = []

        if isinstance(data, pd.DataFrame):
            rx_col = next((c for c in ["network_rx_bytes_sec", "network_rx_mbps", "rx_bytes_per_sec"] if c in data.columns), None)
            tx_col = next((c for c in ["network_tx_bytes_sec", "network_tx_mbps", "tx_bytes_per_sec"] if c in data.columns), None)
            if rx_col and not data[rx_col].empty:
                rx_series = data[rx_col].dropna().tolist()
            if tx_col and not data[tx_col].empty:
                tx_series = data[tx_col].dropna().tolist()

        return {
            "rx_throughput": self.forecast_channel(rx_series, "network_rx_bytes_sec", resource_id, h),
            "tx_throughput": self.forecast_channel(tx_series, "network_tx_bytes_sec", resource_id, h),
        }
