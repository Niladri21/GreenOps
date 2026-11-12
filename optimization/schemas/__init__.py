"""Unified Pydantic data contracts for GreenOps Optimization (`optimization.schemas`)."""

from .carbon import (
    CarbonCalculationError,
    CarbonCalculationInput,
    CarbonCalculationResult,
    FleetCarbonCalculationResult,
)
from .energy import (
    EnergyEstimationError,
    EnergyEstimationInput,
    EnergyEstimationResult,
    FleetEnergyEstimationResult,
)
from .recommendation import (
    RecommendationOutput,
    RecommendationThresholds,
    RecommendationValidationError,
)
from .scenario import (
    CapacitySafetyConfig,
    ScenarioSimulationError,
    ScenarioSimulationResult,
)

__all__ = [
    "CapacitySafetyConfig",
    "CarbonCalculationError",
    "CarbonCalculationInput",
    "CarbonCalculationResult",
    "EnergyEstimationError",
    "EnergyEstimationInput",
    "EnergyEstimationResult",
    "FleetCarbonCalculationResult",
    "FleetEnergyEstimationResult",
    "RecommendationOutput",
    "RecommendationThresholds",
    "RecommendationValidationError",
    "ScenarioSimulationError",
    "ScenarioSimulationResult",
]

