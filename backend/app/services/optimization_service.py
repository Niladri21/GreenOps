import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.optimization_recommendation import OptimizationRecommendation
from app.models.server import Server
from app.models.user import User
from app.schemas.optimization import RecommendationCreate, RecommendationDecision
from app.services import server_service


def create_recommendation(
    db: Session, user: User, data: RecommendationCreate
) -> OptimizationRecommendation:
    server_service.get_server(db, user, data.server_id)  # 404 if not yours
    rec = OptimizationRecommendation(**data.model_dump())
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def list_recommendations(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    approval_status: str | None = None,
    priority: str | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(OptimizationRecommendation)
        .join(Server, OptimizationRecommendation.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(OptimizationRecommendation.server_id == server_id)
    if approval_status:
        query = query.filter(OptimizationRecommendation.approval_status == approval_status)
    if priority:
        query = query.filter(OptimizationRecommendation.priority == priority)
    return (
        query.order_by(OptimizationRecommendation.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_recommendation(
    db: Session, user: User, rec_id: uuid.UUID
) -> OptimizationRecommendation:
    rec = (
        db.query(OptimizationRecommendation)
        .join(Server, OptimizationRecommendation.server_id == Server.id)
        .filter(OptimizationRecommendation.id == rec_id, Server.user_id == user.id)
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return rec


def decide_recommendation(
    db: Session, user: User, rec_id: uuid.UUID, data: RecommendationDecision
) -> OptimizationRecommendation:
    rec = get_recommendation(db, user, rec_id)
    rec.approval_status = data.approval_status
    db.commit()
    db.refresh(rec)
    return rec


def delete_recommendation(db: Session, user: User, rec_id: uuid.UUID) -> None:
    rec = get_recommendation(db, user, rec_id)
    db.delete(rec)
    db.commit()