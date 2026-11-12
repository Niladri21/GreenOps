import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class OptimizationScenario(Base):
    __tablename__ = "optimization_scenarios"
    __table_args__ = (
        CheckConstraint("baseline_energy_kwh >= 0", name="ck_scenarios_baseline_energy"),
        CheckConstraint("projected_energy_kwh >= 0", name="ck_scenarios_projected_energy"),
        CheckConstraint("baseline_carbon_kg >= 0", name="ck_scenarios_baseline_carbon"),
        CheckConstraint("projected_carbon_kg >= 0", name="ck_scenarios_projected_carbon"),
        Index("ix_scenarios_server_created", "server_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    scenario_name: Mapped[str] = mapped_column(String(150), nullable=False)
    baseline_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    projected_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    projected_savings_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_carbon_kg: Mapped[float] = mapped_column(Float, nullable=False)
    projected_carbon_kg: Mapped[float] = mapped_column(Float, nullable=False)
    assumptions: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    server: Mapped["Server"] = relationship(back_populates="scenarios")