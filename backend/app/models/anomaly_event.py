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


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"
    __table_args__ = (
        CheckConstraint(
            "metric_name IN ('cpu', 'ram', 'disk', 'network')", name="ck_anomalies_metric"
        ),
        CheckConstraint("severity IN ('low', 'medium', 'high')", name="ck_anomalies_severity"),
        CheckConstraint(
            "status IN ('new', 'reviewed', 'resolved')", name="ck_anomalies_status"
        ),
        Index("ix_anomalies_server_detected_at", "server_id", "detected_at"),
        Index("ix_anomalies_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    model_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("model_training_runs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    metric_name: Mapped[str] = mapped_column(String(50), nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="new")

    server: Mapped["Server"] = relationship(back_populates="anomalies")
    model_run: Mapped["ModelTrainingRun | None"] = relationship(back_populates="anomalies")