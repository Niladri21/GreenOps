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


class CarbonEstimate(Base):
    __tablename__ = "carbon_estimates"
    __table_args__ = (
        CheckConstraint("carbon_intensity >= 0", name="ck_carbon_intensity"),
        CheckConstraint("energy_kwh >= 0", name="ck_carbon_energy"),
        CheckConstraint("carbon_emissions_kg >= 0", name="ck_carbon_emissions"),
        Index("ix_carbon_server_estimated_at", "server_id", "estimated_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    energy_estimate_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("energy_estimates.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    carbon_intensity: Mapped[float] = mapped_column(Float, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    carbon_emissions_kg: Mapped[float] = mapped_column(Float, nullable=False)
    region: Mapped[str] = mapped_column(String(100), nullable=False)
    estimated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    server: Mapped["Server"] = relationship(back_populates="carbon_estimates")
    energy_estimate: Mapped["EnergyEstimate | None"] = relationship(
        back_populates="carbon_estimates"
    )