import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.sustainability import (
    CarbonCreate,
    CarbonOut,
    EnergyCreate,
    EnergyOut,
    SustainabilitySummary,
)
from app.services import sustainability_service

router = APIRouter(prefix="/sustainability", tags=["Sustainability"])


@router.post("/energy", response_model=SuccessResponse[EnergyOut], status_code=201)
def create_energy(
    data: EnergyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    estimate = sustainability_service.create_energy(db, current_user, data)
    return SuccessResponse(
        data=EnergyOut.model_validate(estimate), message="Energy estimate recorded"
    )


@router.get("/energy", response_model=SuccessResponse[list[EnergyOut]])
def list_energy(
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = sustainability_service.list_energy(db, current_user, server_id, skip, limit)
    return SuccessResponse(data=[EnergyOut.model_validate(i) for i in items])


@router.post("/carbon", response_model=SuccessResponse[CarbonOut], status_code=201)
def create_carbon(
    data: CarbonCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    carbon = sustainability_service.create_carbon(db, current_user, data)
    return SuccessResponse(
        data=CarbonOut.model_validate(carbon), message="Carbon estimate recorded"
    )


@router.get("/carbon", response_model=SuccessResponse[list[CarbonOut]])
def list_carbon(
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = sustainability_service.list_carbon(db, current_user, server_id, skip, limit)
    return SuccessResponse(data=[CarbonOut.model_validate(i) for i in items])


@router.get("/summary", response_model=SuccessResponse[SustainabilitySummary])
def get_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    summary = sustainability_service.get_summary(db, current_user)
    return SuccessResponse(data=summary)