import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RecommendationType = Literal["rightsizing", "scheduling", "consolidation"]
Priority = Literal["low", "medium", "high"]
ApprovalStatus = Literal["pending", "approved", "rejected"]


class RecommendationCreate(BaseModel):
    server_id: uuid.UUID
    recommendation_type: RecommendationType
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    priority: Priority = "medium"
    evidence: dict[str, Any] | None = None
    estimated_energy_saving_kwh: float | None = Field(default=None, ge=0)
    estimated_carbon_saving_kg: float | None = Field(default=None, ge=0)


class RecommendationDecision(BaseModel):
    approval_status: ApprovalStatus


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    server_id: uuid.UUID
    recommendation_type: str
    title: str
    description: str
    priority: str
    evidence: dict[str, Any] | None
    estimated_energy_saving_kwh: float | None
    estimated_carbon_saving_kg: float | None
    approval_status: str
    created_at: datetime