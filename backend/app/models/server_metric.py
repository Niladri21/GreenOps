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


class ServerMetric(Base):
    __tablename__ = "server_metrics"
    __table_args__ = (
        CheckConstraint("cpu_usage BETWEEN 0 AND 100", name="ck_metrics_cpu"),
        CheckConstraint("memory_usage BETWEEN 0 AND 100", name="ck_metrics_memory"),
        CheckConstraint("disk_usage BETWEEN 0 AND 100", name="ck_metrics_disk"),
        CheckConstraint("network_upload_mbps >= 0", name="ck_metrics_upload"),
        CheckConstraint("network_download_mbps >= 0", name="ck_metrics_download"),
        CheckConstraint("source IN ('actual', 'simulated')", name="ck_metrics_source"),
        Index("ix_server_metrics_server_ts", "server_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    server_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("servers.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cpu_usage: Mapped[float] = mapped_column(Float, nullable=False)
    memory_usage: Mapped[float] = mapped_column(Float, nullable=False)
    disk_usage: Mapped[float] = mapped_column(Float, nullable=False)
    network_upload_mbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    network_download_mbps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="actual")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    server: Mapped["Server"] = relationship(back_populates="metrics")