import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.monitoring import (
    AnomalyCreate,
    AnomalyOut,
    AnomalyUpdate,
    MetricCreate,
    MetricOut,
)
from app.services import monitoring_service

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


@router.post("/metrics", response_model=SuccessResponse[MetricOut], status_code=201)
def create_metric(
    data: MetricCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    metric = monitoring_service.create_metric(db, current_user, data)
    return SuccessResponse(data=MetricOut.model_validate(metric), message="Metric recorded")


@router.get(
    "/servers/{server_id}/metrics", response_model=SuccessResponse[list[MetricOut]]
)
def list_metrics(
    server_id: uuid.UUID,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    metrics = monitoring_service.list_metrics(db, current_user, server_id, skip, limit)
    return SuccessResponse(data=[MetricOut.model_validate(m) for m in metrics])


@router.get(
    "/servers/{server_id}/metrics/latest", response_model=SuccessResponse[MetricOut]
)
def latest_metric(
    server_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    metric = monitoring_service.latest_metric(db, current_user, server_id)
    return SuccessResponse(data=MetricOut.model_validate(metric))


@router.get("/anomalies", response_model=SuccessResponse[list[AnomalyOut]])
def list_anomalies(
    server_id: uuid.UUID | None = None,
    status: Literal["new", "reviewed", "resolved"] | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = monitoring_service.list_anomalies(
        db, current_user, server_id, status, skip, limit
    )
    return SuccessResponse(data=[AnomalyOut.model_validate(a) for a in items])


@router.post("/anomalies", response_model=SuccessResponse[AnomalyOut], status_code=201)
def create_anomaly(
    data: AnomalyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    anomaly = monitoring_service.create_anomaly(db, current_user, data)
    return SuccessResponse(data=AnomalyOut.model_validate(anomaly), message="Anomaly recorded")


@router.patch("/anomalies/{anomaly_id}", response_model=SuccessResponse[AnomalyOut])
def update_anomaly(
    anomaly_id: int,
    data: AnomalyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    anomaly = monitoring_service.update_anomaly(db, current_user, anomaly_id, data)
    return SuccessResponse(data=AnomalyOut.model_validate(anomaly), message="Anomaly updated")