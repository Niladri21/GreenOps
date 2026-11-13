import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EnergyCreate(BaseModel):
    server_id: uuid.UUID
    metric_id: int | None = None
    average_power_watts: float = Field(ge=0)
    idle_power_watts: float = Field(ge=0)
    max_power_watts: float = Field(ge=0)
    duration_hours: float = Field(gt=0)
    pue: float | None = Field(default=None, ge=1)
    calculation_method: str = Field(default="average_power_x_duration", max_length=100)

    @model_validator(mode="after")
    def check_power_range(self):
        if self.max_power_watts < self.idle_power_watts:
            raise ValueError("max_power_watts must be >= idle_power_watts")
        return self


class EnergyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: uuid.UUID
    metric_id: int | None
    average_power_watts: float
    idle_power_watts: float
    max_power_watts: float
    duration_hours: float
    energy_kwh: float
    pue: float | None
    calculation_method: str
    estimated_at: datetime


class CarbonCreate(BaseModel):
    energy_estimate_id: int
    carbon_intensity: float = Field(ge=0, description="gCO2 per kWh")
    region: str = Field(min_length=1, max_length=100)


class CarbonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: uuid.UUID
    energy_estimate_id: int | None
    carbon_intensity: float
    energy_kwh: float
    carbon_emissions_kg: float
    region: str
    estimated_at: datetime


class ServerSustainability(BaseModel):
    server_id: uuid.UUID
    server_name: str
    total_energy_kwh: float
    total_carbon_kg: float


class SustainabilitySummary(BaseModel):
    total_energy_kwh: float
    total_carbon_kg: float
    servers: list[ServerSustainability]