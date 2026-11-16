import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.optimization import (
    RecommendationCreate,
    RecommendationDecision,
    RecommendationOut,
)
from app.services import optimization_service

router = APIRouter(prefix="/optimization", tags=["Optimization"])


@router.post(
    "/recommendations",
    response_model=SuccessResponse[RecommendationOut],
    status_code=201,
)
def create_recommendation(
    data: RecommendationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rec = optimization_service.create_recommendation(db, current_user, data)
    return SuccessResponse(
        data=RecommendationOut.model_validate(rec), message="Recommendation created"
    )


@router.get("/recommendations", response_model=SuccessResponse[list[RecommendationOut]])
def list_recommendations(
    server_id: uuid.UUID | None = None,
    approval_status: Literal["pending", "approved", "rejected"] | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = optimization_service.list_recommendations(
        db, current_user, server_id, approval_status, priority, skip, limit
    )
    return SuccessResponse(data=[RecommendationOut.model_validate(i) for i in items])


@router.get(
    "/recommendations/{rec_id}", response_model=SuccessResponse[RecommendationOut]
)
def get_recommendation(
    rec_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rec = optimization_service.get_recommendation(db, current_user, rec_id)
    return SuccessResponse(data=RecommendationOut.model_validate(rec))


@router.patch(
    "/recommendations/{rec_id}", response_model=SuccessResponse[RecommendationOut]
)
def decide_recommendation(
    rec_id: uuid.UUID,
    data: RecommendationDecision,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rec = optimization_service.decide_recommendation(db, current_user, rec_id, data)
    return SuccessResponse(
        data=RecommendationOut.model_validate(rec), message="Recommendation updated"
    )


@router.delete("/recommendations/{rec_id}", response_model=SuccessResponse[None])
def delete_recommendation(
    rec_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    optimization_service.delete_recommendation(db, current_user, rec_id)
    return SuccessResponse(message="Recommendation deleted")