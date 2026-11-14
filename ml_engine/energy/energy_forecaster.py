"""GreenOps ML Engine - Energy Forecaster.

Forecasts future infrastructure power demand (Watts) and cumulative
energy consumption (kWh) over configurable prediction horizons.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import HardwarePowerProfile
from ml_engine.energy.energy_estimator import EnergyEstimator, PowerReading
from ml_engine.forecasting.base import ForecastResult, RidgeRegressionForecaster


@dataclass
class EnergyForecastResult:
    """Represents a forecast of future power draw and energy consumption."""

    metric_name: str
    horizon_steps: int
    predicted_power_watts: List[float]
    projected_energy_kwh: float
    average_projected_watts: float
    confidence: float
    is_measured_baseline: bool
    source: str
    lower_bound_watts: List[float]
    upper_bound_watts: List[float]
    horizon_duration_hours: float

    def to_dict(self) -> Dict[str, Any]:
        """Convert forecast result to dictionary."""
        return {
            "metric_name": self.metric_name,
            "horizon_steps": self.horizon_steps,
            "horizon_duration_hours": round(self.horizon_duration_hours, 4),
            "projected_energy_kwh": round(self.projected_energy_kwh, 4),
            "average_projected_watts": round(self.average_projected_watts, 2),
            "confidence": round(self.confidence, 4),
            "is_measured_baseline": self.is_measured_baseline,
            "source": self.source,
            "predicted_power_watts": [round(w, 2) for w in self.predicted_power_watts],
            "lower_bound_watts": [round(w, 2) for w in self.lower_bound_watts],
            "upper_bound_watts": [round(w, 2) for w in self.upper_bound_watts],
        }


class EnergyForecaster:
    """Forecasts energy consumption using regression over power time series."""

    def __init__(
        self,
        hardware_profile: Optional[HardwarePowerProfile] = None,
        default_horizon_steps: int = 12,
        step_duration_minutes: float = 5.0,
    ):
        self.estimator = EnergyEstimator(hardware_profile=hardware_profile)
        self.default_horizon = default_horizon_steps
        self.step_duration_minutes = step_duration_minutes
        self.forecaster = RidgeRegressionForecaster(horizon=default_horizon_steps)

    def forecast_from_power_history(
        self,
        power_history: List[float],
        horizon: Optional[int] = None,
        is_measured: bool = False,
        source: str = "model:hardware_profile_estimation",
    ) -> EnergyForecastResult:
        """Forecast future power draw given a historical sequence of power readings (Watts)."""
        h = horizon or self.default_horizon
        y = np.asarray(power_history, dtype=np.float64)

        if len(y) == 0:
            # Cold start fallback
            idle_w = self.estimator.profile.idle_watts * self.estimator.profile.pue
            preds = [float(idle_w)] * h
            duration_h = (h * self.step_duration_minutes) / 60.0
            kwh = (idle_w * duration_h) / 1000.0
            return EnergyForecastResult(
                metric_name="energy_consumption",
                horizon_steps=h,
                predicted_power_watts=preds,
                projected_energy_kwh=kwh,
                average_projected_watts=float(idle_w),
                confidence=0.3,
                is_measured_baseline=False,
                source="fallback:cold_start_profile",
                lower_bound_watts=[round(p * 0.9, 2) for p in preds],
                upper_bound_watts=[round(p * 1.1, 2) for p in preds],
                horizon_duration_hours=duration_h,
            )

        # Fit forecaster
        self.forecaster.horizon = h
        forecast_res: ForecastResult = self.forecaster.fit_predict(y, horizon=h)
        predicted_watts = [max(0.0, float(w)) for w in forecast_res.predictions]

        avg_projected_w = float(np.mean(predicted_watts))
        horizon_duration_hours = (h * self.step_duration_minutes) / 60.0
        # Energy formula: kWh = (Watts * hours) / 1000
        projected_kwh = (avg_projected_w * horizon_duration_hours) / 1000.0

        return EnergyForecastResult(
            metric_name="energy_consumption",
            horizon_steps=h,
            predicted_power_watts=predicted_watts,
            projected_energy_kwh=projected_kwh,
            average_projected_watts=avg_projected_w,
            confidence=float(forecast_res.confidence),
            is_measured_baseline=is_measured,
            source=source,
            lower_bound_watts=[max(0.0, float(w)) for w in forecast_res.lower_bounds],
            upper_bound_watts=[max(0.0, float(w)) for w in forecast_res.upper_bounds],
            horizon_duration_hours=horizon_duration_hours,
        )

    def forecast_from_telemetry_df(
        self,
        df: pd.DataFrame,
        horizon: Optional[int] = None,
    ) -> EnergyForecastResult:
        """Derive power history from telemetry DataFrame and forecast future energy consumption."""
        readings: List[PowerReading] = self.estimator.estimate_dataframe(df)
        if not readings:
            return self.forecast_from_power_history([], horizon=horizon)

        power_values = [r.power_watts for r in readings]
        all_measured = all(r.is_measured for r in readings)
        any_measured = any(r.is_measured for r in readings)
        source = (
            "sensor:direct_power_watts"
            if all_measured
            else ("sensor:partial_power_watts" if any_measured else "model:hardware_profile_estimation")
        )

        return self.forecast_from_power_history(
            power_history=power_values,
            horizon=horizon,
            is_measured=all_measured,
            source=source,
        )
