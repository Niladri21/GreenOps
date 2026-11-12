"""GreenOps — Optimization & Sustainability Module (`optimization`).

Exposes unified, FastAPI-compatible entry points for:
    - Energy consumption estimation (`estimate_energy`, `estimate_fleet_energy`, `EnergyEstimator`)
    - Carbon emission calculation (`calculate_carbon_emissions`, `calculate_fleet_carbon_emissions`, `CarbonCalculator`)
    - Explainable optimization recommendations (`generate_recommendations`, `RecommendationEngine`)
    - What-if scenario simulation (`simulate_scenario`, `ScenarioSimulator`)
"""

from .adapters import normalize_cloud_telemetry, normalize_onprem_telemetry
from .carbon import (
    CarbonCalculationError,
    CarbonCalculationInput,
    CarbonCalculationResult,
    CarbonCalculator,
    FleetCarbonCalculationResult,
    RegionalCarbonFactor,
    calculate_carbon_emissions,
    calculate_fleet_carbon_emissions,
    compare_carbon_scenarios,
)
from .energy import (
    EnergyEstimationError,
    EnergyEstimationInput,
    EnergyEstimationResult,
    EnergyEstimator,
    FleetEnergyEstimationResult,
    HardwarePowerProfile,
    estimate_energy,
    estimate_fleet_energy,
)
from .recommendations import (
    RecommendationEngine,
    RecommendationOutput,
    RecommendationThresholds,
    RecommendationValidationError,
    generate_recommendations,
)
from .scenarios import (
    CapacitySafetyConfig,
    ScenarioSimulationError,
    ScenarioSimulationResult,
    ScenarioSimulator,
    simulate_scenario,
)

__all__ = [
    "CapacitySafetyConfig",
    "CarbonCalculationError",
    "CarbonCalculationInput",
    "CarbonCalculationResult",
    "CarbonCalculator",
    "EnergyEstimationError",
    "EnergyEstimationInput",
    "EnergyEstimationResult",
    "EnergyEstimator",
    "FleetCarbonCalculationResult",
    "FleetEnergyEstimationResult",
    "HardwarePowerProfile",
    "RecommendationEngine",
    "RecommendationOutput",
    "RecommendationThresholds",
    "RecommendationValidationError",
    "RegionalCarbonFactor",
    "ScenarioSimulationError",
    "ScenarioSimulationResult",
    "ScenarioSimulator",
    "calculate_carbon_emissions",
    "calculate_fleet_carbon_emissions",
    "compare_carbon_scenarios",
    "estimate_energy",
    "estimate_fleet_energy",
    "generate_recommendations",
    "normalize_cloud_telemetry",
    "normalize_onprem_telemetry",
    "simulate_scenario",
]

