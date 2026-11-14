"""Configuration schemas and default parameters for the GreenOps ML Engine."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ModelType(str, Enum):
    """Supported forecasting algorithm types."""

    LINEAR_REGRESSION = "linear_regression"
    RIDGE_REGRESSION = "ridge_regression"
    RANDOM_FOREST = "random_forest"
    GRADIENT_BOOSTING = "gradient_boosting"
    PERSISTENCE = "persistence"
    REGRESSION = "regression"


class AnomalySeverity(str, Enum):
    """Standardized anomaly severity levels."""

    NORMAL = "normal"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RecommendationCategory(str, Enum):
    """Optimization recommendation categories."""

    CPU = "cpu"
    MEMORY = "memory"
    DISK = "disk"
    NETWORK = "network"
    ENERGY = "energy"
    GENERAL = "general"
    CPU_UNDERUTILIZATION = "cpu_underutilization"
    CPU_BOTTLENECK = "cpu_bottleneck"
    MEMORY_PRESSURE = "memory_pressure"
    DISK_CAPACITY_RISK = "disk_capacity_risk"
    NETWORK_BANDWIDTH_RISK = "network_bandwidth_risk"
    ENERGY_INEFFICIENCY = "energy_inefficiency"


class ForecastingConfig(BaseModel):
    """Configuration for resource utilization forecasting."""

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    default_horizon_minutes: int = Field(default=15, ge=1, le=1440)
    horizon_options: List[int] = Field(default_factory=lambda: [5, 15, 30, 60])
    min_history_samples: int = Field(default=4, ge=2, description="Minimum samples required before inference.")
    default_algorithm: ModelType = Field(default=ModelType.LINEAR_REGRESSION)
    default_horizon_steps: int = Field(default=12, ge=1)

    @property
    def horizon_steps(self) -> int:
        return self.default_horizon_steps


class HardwarePowerProfile(BaseModel):
    """Hardware energy estimation parameters for physical servers and cloud compute."""

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    profile_name: str = Field(default="generic_x86_server")
    idle_power_watts: float = Field(default=40.0, ge=1.0)
    max_power_watts: float = Field(default=200.0, ge=10.0)
    memory_power_per_gb_watts: float = Field(default=0.375, ge=0.0)
    disk_watts_active: float = Field(default=8.0, ge=0.0)
    pue: float = Field(default=1.2, ge=1.0, le=3.0)
    carbon_intensity_kg_kwh: float = Field(default=0.475, ge=0.0)

    # Aliases
    @property
    def idle_watts(self) -> float:
        return self.idle_power_watts

    @property
    def tdp_watts(self) -> float:
        return self.max_power_watts

    @property
    def ram_watts_per_gb(self) -> float:
        return self.memory_power_per_gb_watts

    def __init__(self, **data: Any):
        # Map common aliases if passed in kwargs
        if "idle_watts" in data and "idle_power_watts" not in data:
            data["idle_power_watts"] = data.pop("idle_watts")
        if "tdp_watts" in data and "max_power_watts" not in data:
            data["max_power_watts"] = data.pop("tdp_watts")
        if "ram_watts_per_gb" in data and "memory_power_per_gb_watts" not in data:
            data["memory_power_per_gb_watts"] = data.pop("ram_watts_per_gb")
        super().__init__(**data)


class AnomalyDetectionConfig(BaseModel):
    """Thresholds and algorithm parameters for infrastructure anomaly detection."""

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    contamination: float = Field(default=0.05, ge=0.001, le=0.5)
    zscore_threshold: float = Field(default=3.0, ge=1.0)
    rolling_window_size: int = Field(default=15, ge=2)
    cpu_critical_threshold: float = Field(default=95.0, ge=0.0, le=100.0)
    memory_critical_threshold: float = Field(default=95.0, ge=0.0, le=100.0)
    disk_critical_threshold: float = Field(default=95.0, ge=0.0, le=100.0)

    @property
    def z_threshold(self) -> float:
        return self.zscore_threshold


class OptimizationConfig(BaseModel):
    """Thresholds for generating human-reviewed optimization recommendations."""

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    underutilized_cpu_pct: float = Field(default=10.0, ge=0.0, le=50.0)
    high_cpu_pct: float = Field(default=85.0, ge=50.0, le=100.0)
    high_memory_pct: float = Field(default=85.0, ge=50.0, le=100.0)
    disk_critical_pct: float = Field(default=85.0, ge=50.0, le=100.0)
    storage_exhaustion_warning_days: float = Field(default=14.0, gt=0.0)
    min_confidence_score: float = Field(default=0.70, ge=0.0, le=1.0)

    # Aliases
    @property
    def underutilized_cpu_threshold(self) -> float:
        return self.underutilized_cpu_pct

    @property
    def overutilized_cpu_threshold(self) -> float:
        return self.high_cpu_pct

    @property
    def memory_risk_threshold(self) -> float:
        return self.high_memory_pct

    @property
    def disk_critical_threshold(self) -> float:
        return self.disk_critical_pct


class MLEngineConfig(BaseModel):
    """Master configuration container for the GreenOps ML Engine."""

    model_config = ConfigDict(extra="ignore", arbitrary_types_allowed=True)

    forecasting: ForecastingConfig = Field(default_factory=ForecastingConfig)
    power_profile: HardwarePowerProfile = Field(default_factory=HardwarePowerProfile)
    anomaly: AnomalyDetectionConfig = Field(default_factory=AnomalyDetectionConfig)
    optimization: OptimizationConfig = Field(default_factory=OptimizationConfig)
    model_storage_dir: str = Field(default="ml_engine/artifacts")

    @property
    def hardware(self) -> HardwarePowerProfile:
        return self.power_profile
