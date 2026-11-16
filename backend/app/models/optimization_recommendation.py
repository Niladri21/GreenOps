import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class OptimizationRecommendation(Base):
    __tablename__ = "optimization_recommendations"
    __table_args__ = (
        CheckConstraint(
            "recommendation_type IN ('rightsizing', 'scheduling', 'consolidation')",
            name="ck_recommendations_type",
        ),
        CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_recommendations_priority"),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_recommendations_approval",
        ),
        CheckConstraint(
            "estimated_energy_saving_kwh IS NULL OR estimated_energy_saving_kwh >= 0",
            name="ck_recommendations_energy_saving",
        ),
        CheckConstraint(
            "estimated_carbon_saving_kg IS NULL OR estimated_carbon_saving_kg >= 0",
            name="ck_recommendations_carbon_saving",
        ),
        Index("ix_recommendations_server_created", "server_id", "created_at"),
        Index("ix_recommendations_approval_status", "approval_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    recommendation_type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    estimated_energy_saving_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_carbon_saving_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    server: Mapped["Server"] = relationship(back_populates="recommendations")