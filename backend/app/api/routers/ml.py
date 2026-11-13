import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.ml import (
    PredictionCreate,
    PredictionOut,
    TrainingRunCreate,
    TrainingRunOut,
    TrainingRunUpdate,
)
from app.services import ml_service

router = APIRouter(prefix="/ml", tags=["ML"])


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    role = current_user.role.value if hasattr(current_user.role, "value") else current_user.role
    if role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


# ---------- training runs ----------
@router.post("/training-runs", response_model=SuccessResponse[TrainingRunOut], status_code=201)
def create_run(
    data: TrainingRunCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    run = ml_service.create_run(db, data)
    return SuccessResponse(data=TrainingRunOut.model_validate(run), message="Training run created")


@router.get("/training-runs", response_model=SuccessResponse[list[TrainingRunOut]])
def list_runs(
    status: Literal["running", "completed", "failed"] | None = None,
    model_name: str | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    runs = ml_service.list_runs(db, status, model_name, skip, limit)
    return SuccessResponse(data=[TrainingRunOut.model_validate(r) for r in runs])


@router.get("/training-runs/{run_id}", response_model=SuccessResponse[TrainingRunOut])
def get_run(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    run = ml_service.get_run(db, run_id)
    return SuccessResponse(data=TrainingRunOut.model_validate(run))


@router.patch("/training-runs/{run_id}", response_model=SuccessResponse[TrainingRunOut])
def update_run(
    run_id: uuid.UUID,
    data: TrainingRunUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    run = ml_service.update_run(db, run_id, data)
    return SuccessResponse(data=TrainingRunOut.model_validate(run), message="Training run updated")


# ---------- predictions ----------
@router.post("/predictions", response_model=SuccessResponse[PredictionOut], status_code=201)
def create_prediction(
    data: PredictionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prediction = ml_service.create_prediction(db, current_user, data)
    return SuccessResponse(
        data=PredictionOut.model_validate(prediction), message="Prediction recorded"
    )


@router.get("/predictions", response_model=SuccessResponse[list[PredictionOut]])
def list_predictions(
    server_id: uuid.UUID | None = None,
    prediction_type: Literal["forecast", "cluster"] | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = ml_service.list_predictions(db, current_user, server_id, prediction_type, skip, limit)
    return SuccessResponse(data=[PredictionOut.model_validate(i) for i in items])


@router.get(
    "/servers/{server_id}/predictions/latest",
    response_model=SuccessResponse[PredictionOut],
)
def latest_prediction(
    server_id: uuid.UUID,
    prediction_type: Literal["forecast", "cluster"] | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prediction = ml_service.latest_prediction(db, current_user, server_id, prediction_type)
    return SuccessResponse(data=PredictionOut.model_validate(prediction))