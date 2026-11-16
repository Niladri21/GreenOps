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


class EnergyEstimate(Base):
    __tablename__ = "energy_estimates"
    __table_args__ = (
        CheckConstraint("average_power_watts >= 0", name="ck_energy_avg_power"),
        CheckConstraint("idle_power_watts >= 0", name="ck_energy_idle_power"),
        CheckConstraint("max_power_watts >= idle_power_watts", name="ck_energy_max_power"),
        CheckConstraint("duration_hours > 0", name="ck_energy_duration"),
        CheckConstraint("energy_kwh >= 0", name="ck_energy_kwh"),
        CheckConstraint("pue IS NULL OR pue >= 1", name="ck_energy_pue"),
        Index("ix_energy_server_estimated_at", "server_id", "estimated_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    metric_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("server_metrics.id", ondelete="SET NULL"), index=True, nullable=True
    )
    average_power_watts: Mapped[float] = mapped_column(Float, nullable=False)
    idle_power_watts: Mapped[float] = mapped_column(Float, nullable=False)
    max_power_watts: Mapped[float] = mapped_column(Float, nullable=False)
    duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    pue: Mapped[float | None] = mapped_column(Float, nullable=True)
    calculation_method: Mapped[str] = mapped_column(String(100), nullable=False)
    estimated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    server: Mapped["Server"] = relationship(back_populates="energy_estimates")
    carbon_estimates: Mapped[list["CarbonEstimate"]] = relationship(
        back_populates="energy_estimate"
    )