"""Pydantic schemas for optimization recommendations (`optimization.schemas.recommendation`)."""

from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.recommendations.engine import (
    RecommendationOutput,
    RecommendationThresholds,
    RecommendationValidationError,
)

__all__ = [
    "RecommendationOutput",
    "RecommendationThresholds",
    "RecommendationValidationError",
]
