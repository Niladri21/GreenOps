import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ScenarioCreate(BaseModel):
    server_id: uuid.UUID
    scenario_name: str = Field(min_length=1, max_length=150)
    baseline_energy_kwh: float = Field(ge=0)
    baseline_carbon_kg: float = Field(ge=0)
    reduction_percent: float = Field(ge=0, le=100)
    assumptions: dict[str, Any] | None = None


class ScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    server_id: uuid.UUID
    scenario_name: str
    baseline_energy_kwh: float
    projected_energy_kwh: float
    projected_savings_kwh: float
    baseline_carbon_kg: float
    projected_carbon_kg: float
    assumptions: dict[str, Any] | None
    created_at: datetime