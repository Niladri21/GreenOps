"""Pydantic schemas for energy consumption estimation (`optimization.schemas.energy`)."""

from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.energy.estimator import (
    EnergyEstimationError,
    EnergyEstimationInput,
    EnergyEstimationResult,
    FleetEnergyEstimationResult,
)

__all__ = [
    "EnergyEstimationError",
    "EnergyEstimationInput",
    "EnergyEstimationResult",
    "FleetEnergyEstimationResult",
]
