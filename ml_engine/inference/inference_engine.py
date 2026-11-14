"""GreenOps ML Engine - Unified Inference Gateway.

Single entry-point inference pipeline consuming raw telemetry, DataFrames,
or Prompt 3 PreparedMLDataset objects and producing forecasts, energy demand,
anomalies, and actionable optimization recommendations.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Union
import numpy as np
import pandas as pd

from ml_engine.anomaly_detection.anomaly_detector import MultiMetricAnomalyDetector
from ml_engine.anomaly_detection.anomaly_scoring import AnomalyRecord
from ml_engine.config.ml_config import MLEngineConfig
from ml_engine.energy.energy_estimator import EnergyConsumption, EnergyEstimator, PowerReading
from ml_engine.energy.energy_forecaster import EnergyForecaster, EnergyForecastResult
from ml_engine.forecasting.cpu_predictor import CPUPredictor
from ml_engine.forecasting.disk_predictor import DiskPredictor
from ml_engine.forecasting.memory_predictor import MemoryPredictor
from ml_engine.forecasting.network_predictor import NetworkPredictor
from ml_engine.optimization.recommendation_engine import (
    OptimizationRecommendation,
    RecommendationEngine,
)


@dataclass
class InferenceOutput:
    """Consolidated inference result containing all model outputs and health assessments."""

    resource_id: str
    timestamp: datetime
    system_status: str  # "HEALTHY", "WARNING", "CRITICAL"
    latency_ms: float
    cpu_forecast: Dict[str, Any]
    memory_forecast: Dict[str, Any]
    disk_forecast: Dict[str, Any]
    network_forecast: Dict[str, Any]
    energy_status: Dict[str, Any]
    energy_forecast: Dict[str, Any]
    anomalies: List[Dict[str, Any]] = field(default_factory=list)
    recommendations: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert complete inference output to dictionary."""
        return {
            "resource_id": self.resource_id,
            "timestamp": self.timestamp.isoformat(),
            "system_status": self.system_status,
            "latency_ms": round(self.latency_ms, 2),
            "forecasts": {
                "cpu": self.cpu_forecast,
                "memory": self.memory_forecast,
                "disk": self.disk_forecast,
                "network": self.network_forecast,
            },
            "energy": {
                "current": self.energy_status,
                "forecast": self.energy_forecast,
            },
            "anomalies": self.anomalies,
            "recommendations": self.recommendations,
        }


class GreenOpsMLEngine:
    """Unified Machine Learning Engine for GreenOps."""

    def __init__(self, config: Optional[MLEngineConfig] = None):
        self.config = config or MLEngineConfig()

        # Forecasters
        self.cpu_predictor = CPUPredictor(default_horizon=self.config.forecasting.default_horizon_steps)
        self.mem_predictor = MemoryPredictor(default_horizon=self.config.forecasting.default_horizon_steps)
        self.disk_predictor = DiskPredictor(default_horizon=self.config.forecasting.default_horizon_steps)
        self.net_predictor = NetworkPredictor(default_horizon=self.config.forecasting.default_horizon_steps)

        # Energy Modules
        self.energy_estimator = EnergyEstimator(hardware_profile=self.config.hardware)
        self.energy_forecaster = EnergyForecaster(
            hardware_profile=self.config.hardware,
            default_horizon_steps=self.config.forecasting.default_horizon_steps,
        )

        # Anomaly Detector & Optimization
        self.anomaly_detector = MultiMetricAnomalyDetector(config=self.config.anomaly)
        self.recommendation_engine = RecommendationEngine(config=self.config.optimization)

    def _convert_to_dataframe(self, data: Any) -> pd.DataFrame:
        """Convert input data (dict, list, PreparedMLDataset, or DataFrame) into a DataFrame."""
        if isinstance(data, pd.DataFrame):
            return data.copy()

        # Check for Prompt 3 PreparedMLDataset
        if hasattr(data, "to_dataframe") and callable(getattr(data, "to_dataframe")):
            return data.to_dataframe()

        if hasattr(data, "features") and isinstance(data.features, (np.ndarray, list)):
            cols = getattr(data, "feature_names", None)
            return pd.DataFrame(data.features, columns=cols)

        if isinstance(data, dict):
            # Single sample dictionary
            return pd.DataFrame([data])

        if isinstance(data, list):
            if len(data) > 0 and isinstance(data[0], dict):
                return pd.DataFrame(data)
            return pd.DataFrame(data)

        return pd.DataFrame()

    def predict(
        self,
        data: Any,
        resource_id: str = "host",
        horizon: Optional[int] = None,
    ) -> InferenceOutput:
        """Execute full ML pipeline inference across all domains.

        Parameters
        ----------
        data : Any
            Telemetry sample, DataFrame, or Prompt 3 PreparedMLDataset.
        resource_id : str
            Identifier of the system host or container.
        horizon : Optional[int]
            Forecasting steps.
        """
        start_t = time.perf_counter()
        now = datetime.now(timezone.utc)
        h = horizon or self.config.forecasting.default_horizon_steps

        df = self._convert_to_dataframe(data)

        # 1. Resource Forecasting
        cpu_forecast = self.cpu_predictor.predict(df, horizon=h)
        mem_forecast = self.mem_predictor.predict(df, horizon=h)
        disk_forecast = self.disk_predictor.predict(df, horizon=h)
        net_forecast = self.net_predictor.predict(df, horizon=h)

        forecast_map = {
            "cpu_percent": cpu_forecast,
            "memory_percent": mem_forecast,
            "disk_percent": disk_forecast,
            "network_throughput": net_forecast.get("rx_throughput"),
        }

        # 2. Energy Estimation & Forecasting
        power_readings: List[PowerReading] = self.energy_estimator.estimate_dataframe(df)
        current_power: PowerReading
        if power_readings:
            current_power = power_readings[-1]
        else:
            current_power = self.energy_estimator.estimate_power_from_telemetry(
                cpu_utilization_pct=cpu_forecast.predictions[-1] if cpu_forecast.predictions else 0.0
            )

        energy_forecast_res: EnergyForecastResult = self.energy_forecaster.forecast_from_power_history(
            power_history=[p.power_watts for p in power_readings] if power_readings else [current_power.power_watts],
            horizon=h,
            is_measured=current_power.is_measured,
            source=current_power.source,
        )

        # 3. Anomaly Detection
        latest_metrics: Dict[str, float] = {}
        if not df.empty:
            last_row = df.iloc[-1]
            for col in df.columns:
                val = last_row[col]
                if pd.api.types.is_numeric_dtype(type(val)) or isinstance(val, (int, float, np.number)):
                    if not pd.isna(val):
                        latest_metrics[col] = float(val)

        anomalies: List[AnomalyRecord] = self.anomaly_detector.evaluate_sample(
            current_metrics=latest_metrics,
            history_df=df,
            resource_id=resource_id,
        )

        # 4. Optimization Recommendations
        recs: List[OptimizationRecommendation] = self.recommendation_engine.generate_recommendations(
            telemetry_df=df,
            forecasts=forecast_map,
            power_readings=power_readings,
            resource_id=resource_id,
        )

        # Determine System Health
        critical_anomalies = any(a.severity.value == "critical" for a in anomalies)
        high_anomalies = any(a.severity.value in ["high", "critical"] for a in anomalies)
        critical_recs = any(r.priority == "critical" for r in recs)

        if critical_anomalies or critical_recs:
            status = "CRITICAL"
        elif high_anomalies or len(recs) > 0:
            status = "WARNING"
        else:
            status = "HEALTHY"

        latency_ms = (time.perf_counter() - start_t) * 1000.0

        return InferenceOutput(
            resource_id=resource_id,
            timestamp=now,
            system_status=status,
            latency_ms=latency_ms,
            cpu_forecast=cpu_forecast.to_dict(),
            memory_forecast=mem_forecast.to_dict(),
            disk_forecast=disk_forecast.to_dict(),
            network_forecast={k: v.to_dict() for k, v in net_forecast.items()},
            energy_status=current_power.to_dict(),
            energy_forecast=energy_forecast_res.to_dict(),
            anomalies=[a.to_dict() for a in anomalies],
            recommendations=[r.to_dict() for r in recs],
        )
