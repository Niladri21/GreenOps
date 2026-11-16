import uuid

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.carbon_estimate import CarbonEstimate
from app.models.energy_estimate import EnergyEstimate
from app.models.server import Server
from app.models.server_metric import ServerMetric
from app.models.user import User
from app.schemas.sustainability import (
    CarbonCreate,
    EnergyCreate,
    ServerSustainability,
    SustainabilitySummary,
)
from app.services import server_service


# ---------- energy ----------
def create_energy(db: Session, user: User, data: EnergyCreate) -> EnergyEstimate:
    server_service.get_server(db, user, data.server_id)  # 404 if not yours

    if data.metric_id is not None:
        metric = (
            db.query(ServerMetric)
            .filter(
                ServerMetric.id == data.metric_id,
                ServerMetric.server_id == data.server_id,
            )
            .first()
        )
        if not metric:
            raise HTTPException(
                status_code=400, detail="metric_id does not belong to this server"
            )

    energy_kwh = data.average_power_watts * data.duration_hours / 1000
    if data.pue:
        energy_kwh *= data.pue

    estimate = EnergyEstimate(**data.model_dump(), energy_kwh=round(energy_kwh, 6))
    db.add(estimate)
    db.commit()
    db.refresh(estimate)
    return estimate


def list_energy(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(EnergyEstimate)
        .join(Server, EnergyEstimate.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(EnergyEstimate.server_id == server_id)
    return (
        query.order_by(EnergyEstimate.estimated_at.desc()).offset(skip).limit(limit).all()
    )


def _get_energy(db: Session, user: User, energy_id: int) -> EnergyEstimate:
    estimate = (
        db.query(EnergyEstimate)
        .join(Server, EnergyEstimate.server_id == Server.id)
        .filter(EnergyEstimate.id == energy_id, Server.user_id == user.id)
        .first()
    )
    if not estimate:
        raise HTTPException(status_code=404, detail="Energy estimate not found")
    return estimate


# ---------- carbon ----------
def create_carbon(db: Session, user: User, data: CarbonCreate) -> CarbonEstimate:
    energy = _get_energy(db, user, data.energy_estimate_id)
    emissions_kg = energy.energy_kwh * data.carbon_intensity / 1000  # gCO2 -> kg

    carbon = CarbonEstimate(
        server_id=energy.server_id,
        energy_estimate_id=energy.id,
        carbon_intensity=data.carbon_intensity,
        energy_kwh=energy.energy_kwh,
        carbon_emissions_kg=round(emissions_kg, 6),
        region=data.region,
    )
    db.add(carbon)
    db.commit()
    db.refresh(carbon)
    return carbon


def list_carbon(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(CarbonEstimate)
        .join(Server, CarbonEstimate.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(CarbonEstimate.server_id == server_id)
    return (
        query.order_by(CarbonEstimate.estimated_at.desc()).offset(skip).limit(limit).all()
    )


# ---------- summary ----------
def get_summary(db: Session, user: User) -> SustainabilitySummary:
    energy_rows = dict(
        db.query(EnergyEstimate.server_id, func.sum(EnergyEstimate.energy_kwh))
        .join(Server, EnergyEstimate.server_id == Server.id)
        .filter(Server.user_id == user.id)
        .group_by(EnergyEstimate.server_id)
        .all()
    )
    carbon_rows = dict(
        db.query(CarbonEstimate.server_id, func.sum(CarbonEstimate.carbon_emissions_kg))
        .join(Server, CarbonEstimate.server_id == Server.id)
        .filter(Server.user_id == user.id)
        .group_by(CarbonEstimate.server_id)
        .all()
    )

    servers = db.query(Server).filter(Server.user_id == user.id).all()
    items = [
        ServerSustainability(
            server_id=s.id,
            server_name=s.server_name,
            total_energy_kwh=round(float(energy_rows.get(s.id) or 0), 6),
            total_carbon_kg=round(float(carbon_rows.get(s.id) or 0), 6),
        )
        for s in servers
    ]
    return SustainabilitySummary(
        total_energy_kwh=round(sum(i.total_energy_kwh for i in items), 6),
        total_carbon_kg=round(sum(i.total_carbon_kg for i in items), 6),
        servers=items,
    )