import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.scenario import ScenarioCreate, ScenarioOut
from app.services import scenario_service

router = APIRouter(prefix="/scenarios", tags=["Scenarios"])


@router.post("", response_model=SuccessResponse[ScenarioOut], status_code=201)
def create_scenario(
    data: ScenarioCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    scenario = scenario_service.create_scenario(db, current_user, data)
    return SuccessResponse(
        data=ScenarioOut.model_validate(scenario), message="Scenario created"
    )


@router.get("", response_model=SuccessResponse[list[ScenarioOut]])
def list_scenarios(
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = scenario_service.list_scenarios(db, current_user, server_id, skip, limit)
    return SuccessResponse(data=[ScenarioOut.model_validate(i) for i in items])


@router.get("/{scenario_id}", response_model=SuccessResponse[ScenarioOut])
def get_scenario(
    scenario_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    scenario = scenario_service.get_scenario(db, current_user, scenario_id)
    return SuccessResponse(data=ScenarioOut.model_validate(scenario))


@router.delete("/{scenario_id}", response_model=SuccessResponse[None])
def delete_scenario(
    scenario_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    scenario_service.delete_scenario(db, current_user, scenario_id)
    return SuccessResponse(message="Scenario deleted")