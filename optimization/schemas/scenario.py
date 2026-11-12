"""Pydantic schemas for GreenOps scenario simulation (`optimization.schemas.scenario`)."""

from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.scenarios.simulator import (
    CapacitySafetyConfig,
    ScenarioSimulationError,
    ScenarioSimulationResult,
)

__all__ = [
    "CapacitySafetyConfig",
    "ScenarioSimulationError",
    "ScenarioSimulationResult",
]

