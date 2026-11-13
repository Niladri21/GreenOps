import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ModelPrediction(Base):
    __tablename__ = "model_predictions"
    __table_args__ = (
        CheckConstraint("prediction_type IN ('forecast', 'cluster')", name="ck_predictions_type"),
        CheckConstraint(
            "predicted_cpu IS NULL OR predicted_cpu BETWEEN 0 AND 100", name="ck_predictions_cpu"
        ),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name="ck_predictions_confidence"
        ),
        Index("ix_predictions_server_predicted_at", "server_id", "predicted_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    model_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("model_training_runs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    prediction_type: Mapped[str] = mapped_column(String(50), nullable=False)
    predicted_cpu: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    target_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cluster_label: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    server: Mapped["Server"] = relationship(back_populates="predictions")
    model_run: Mapped["ModelTrainingRun | None"] = relationship(back_populates="predictions")