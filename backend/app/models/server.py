import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Server(Base):
    __tablename__ = "servers"
    __table_args__ = (
        CheckConstraint("status IN ('online', 'offline')", name="ck_servers_status"),
        CheckConstraint(
            "environment IN ('local', 'cloud', 'production')", name="ck_servers_environment"
        ),
        UniqueConstraint("user_id", "hostname", name="uq_servers_user_hostname"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    server_name: Mapped[str] = mapped_column(String(100), nullable=False)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    operating_system: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[str] = mapped_column(String(50), nullable=False, default="local")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="offline")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    owner: Mapped["User"] = relationship(back_populates="servers")
    metrics: Mapped[list["ServerMetric"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    predictions: Mapped[list["ModelPrediction"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    anomalies: Mapped[list["AnomalyEvent"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    recommendations: Mapped[list["OptimizationRecommendation"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    energy_estimates: Mapped[list["EnergyEstimate"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    carbon_estimates: Mapped[list["CarbonEstimate"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    scenarios: Mapped[list["OptimizationScenario"]] = relationship(
        back_populates="server", cascade="all, delete-orphan", passive_deletes=True
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="server")