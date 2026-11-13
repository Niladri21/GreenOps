import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.model_prediction import ModelPrediction
from app.models.model_training_run import ModelTrainingRun
from app.models.server import Server
from app.models.user import User
from app.schemas.ml import PredictionCreate, TrainingRunCreate, TrainingRunUpdate
from app.services import server_service


# ---------- training runs (shared, admin writes) ----------
def create_run(db: Session, data: TrainingRunCreate) -> ModelTrainingRun:
    run = ModelTrainingRun(**data.model_dump())
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A run with this model name and version already exists"
        )
    db.refresh(run)
    return run


def list_runs(
    db: Session,
    status: str | None = None,
    model_name: str | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = db.query(ModelTrainingRun)
    if status:
        query = query.filter(ModelTrainingRun.status == status)
    if model_name:
        query = query.filter(ModelTrainingRun.model_name == model_name)
    return query.order_by(ModelTrainingRun.trained_at.desc()).offset(skip).limit(limit).all()


def get_run(db: Session, run_id: uuid.UUID) -> ModelTrainingRun:
    run = db.query(ModelTrainingRun).filter(ModelTrainingRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Training run not found")
    return run


def update_run(db: Session, run_id: uuid.UUID, data: TrainingRunUpdate) -> ModelTrainingRun:
    run = get_run(db, run_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(run, field, value)
    db.commit()
    db.refresh(run)
    return run


# ---------- predictions (owned through the server) ----------
def create_prediction(db: Session, user: User, data: PredictionCreate) -> ModelPrediction:
    server_service.get_server(db, user, data.server_id)  # 404 if not yours
    if data.model_run_id is not None:
        if not db.query(ModelTrainingRun).filter(
            ModelTrainingRun.id == data.model_run_id
        ).first():
            raise HTTPException(status_code=400, detail="model_run_id does not exist")

    prediction = ModelPrediction(**data.model_dump())
    db.add(prediction)
    db.commit()
    db.refresh(prediction)
    return prediction


def list_predictions(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    prediction_type: str | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(ModelPrediction)
        .join(Server, ModelPrediction.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(ModelPrediction.server_id == server_id)
    if prediction_type:
        query = query.filter(ModelPrediction.prediction_type == prediction_type)
    return query.order_by(ModelPrediction.predicted_at.desc()).offset(skip).limit(limit).all()


def latest_prediction(
    db: Session, user: User, server_id: uuid.UUID, prediction_type: str | None = None
) -> ModelPrediction:
    server_service.get_server(db, user, server_id)
    query = db.query(ModelPrediction).filter(ModelPrediction.server_id == server_id)
    if prediction_type:
        query = query.filter(ModelPrediction.prediction_type == prediction_type)
    prediction = query.order_by(ModelPrediction.predicted_at.desc()).first()
    if not prediction:
        raise HTTPException(status_code=404, detail="No predictions yet for this server")
    return prediction