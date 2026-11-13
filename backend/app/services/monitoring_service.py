import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.anomaly_event import AnomalyEvent
from app.models.server import Server
from app.models.server_metric import ServerMetric
from app.models.user import User
from app.schemas.monitoring import AnomalyCreate, AnomalyUpdate, MetricCreate
from app.services import server_service


# ---------- metrics ----------
def create_metric(db: Session, user: User, data: MetricCreate) -> ServerMetric:
    server_service.get_server(db, user, data.server_id)  # 404 if not yours
    metric = ServerMetric(**data.model_dump())
    db.add(metric)
    db.commit()
    db.refresh(metric)
    return metric


def list_metrics(
    db: Session, user: User, server_id: uuid.UUID, skip: int = 0, limit: int = 100
):
    server_service.get_server(db, user, server_id)
    return (
        db.query(ServerMetric)
        .filter(ServerMetric.server_id == server_id)
        .order_by(ServerMetric.timestamp.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def latest_metric(db: Session, user: User, server_id: uuid.UUID) -> ServerMetric:
    server_service.get_server(db, user, server_id)
    metric = (
        db.query(ServerMetric)
        .filter(ServerMetric.server_id == server_id)
        .order_by(ServerMetric.timestamp.desc())
        .first()
    )
    if not metric:
        raise HTTPException(status_code=404, detail="No metrics recorded yet")
    return metric


# ---------- anomalies ----------
def create_anomaly(db: Session, user: User, data: AnomalyCreate) -> AnomalyEvent:
    server_service.get_server(db, user, data.server_id)
    anomaly = AnomalyEvent(**data.model_dump())
    db.add(anomaly)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid model_run_id")
    db.refresh(anomaly)
    return anomaly


def list_anomalies(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    status: str | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(AnomalyEvent)
        .join(Server, AnomalyEvent.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(AnomalyEvent.server_id == server_id)
    if status:
        query = query.filter(AnomalyEvent.status == status)
    return query.order_by(AnomalyEvent.detected_at.desc()).offset(skip).limit(limit).all()


def update_anomaly(
    db: Session, user: User, anomaly_id: int, data: AnomalyUpdate
) -> AnomalyEvent:
    anomaly = (
        db.query(AnomalyEvent)
        .join(Server, AnomalyEvent.server_id == Server.id)
        .filter(AnomalyEvent.id == anomaly_id, Server.user_id == user.id)
        .first()
    )
    if not anomaly:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    anomaly.status = data.status
    db.commit()
    db.refresh(anomaly)
    return anomaly