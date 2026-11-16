import logging
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.common import SuccessResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["System"])


class HealthData(BaseModel):
    app: str
    environment: str
    database: str
    models_loaded: int = 0  # wired up in Phase 4


@router.get("/health", response_model=SuccessResponse[HealthData])
def health(response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    db_status = "up"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Database health check failed")
        db_status = "down"
        response.status_code = 503

    return SuccessResponse(
        data=HealthData(app=settings.app_name, environment=settings.app_env, database=db_status)
    )