"""Pydantic schemas for carbon emissions calculation (`optimization.schemas.carbon`)."""

from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.carbon.calculator import (
    CarbonCalculationError,
    CarbonCalculationInput,
    CarbonCalculationResult,
    FleetCarbonCalculationResult,
)

__all__ = [
    "CarbonCalculationError",
    "CarbonCalculationInput",
    "CarbonCalculationResult",
    "FleetCarbonCalculationResult",
]
