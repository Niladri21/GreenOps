"""GreenOps Scenario Simulation & What-If Analysis (`optimization.scenarios`)."""

from .baseline import build_baseline_state
from .comparison import compare_baseline_and_proposed
from .simulator import (
    SCENARIO_CAPACITY_PLANNING,
    SCENARIO_CPU_OPTIMIZATION,
    SCENARIO_MEMORY_OPTIMIZATION,
    SCENARIO_OVERPROVISIONED_REDUCTION,
    SCENARIO_SERVER_RIGHTSIZING,
    SCENARIO_WORKLOAD_CONSOLIDATION,
    SUPPORTED_SCENARIO_TYPES,
    CapacitySafetyConfig,
    ScenarioSimulationError,
    ScenarioSimulationResult,
    ScenarioSimulator,
    simulate_scenario,
)

__all__ = [
    "CapacitySafetyConfig",
    "SCENARIO_CAPACITY_PLANNING",
    "SCENARIO_CPU_OPTIMIZATION",
    "SCENARIO_MEMORY_OPTIMIZATION",
    "SCENARIO_OVERPROVISIONED_REDUCTION",
    "SCENARIO_SERVER_RIGHTSIZING",
    "SCENARIO_WORKLOAD_CONSOLIDATION",
    "SUPPORTED_SCENARIO_TYPES",
    "ScenarioSimulationError",
    "ScenarioSimulationResult",
    "ScenarioSimulator",
    "build_baseline_state",
    "compare_baseline_and_proposed",
    "simulate_scenario",
]

