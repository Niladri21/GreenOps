import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.optimization_scenario import OptimizationScenario
from app.models.server import Server
from app.models.user import User
from app.schemas.scenario import ScenarioCreate
from app.services import server_service


def create_scenario(db: Session, user: User, data: ScenarioCreate) -> OptimizationScenario:
    server_service.get_server(db, user, data.server_id)  # 404 if not yours

    factor = 1 - data.reduction_percent / 100
    projected_energy = data.baseline_energy_kwh * factor
    projected_carbon = data.baseline_carbon_kg * factor
    savings = data.baseline_energy_kwh - projected_energy

    assumptions = dict(data.assumptions or {})
    assumptions["reduction_percent"] = data.reduction_percent

    scenario = OptimizationScenario(
        server_id=data.server_id,
        scenario_name=data.scenario_name,
        baseline_energy_kwh=data.baseline_energy_kwh,
        projected_energy_kwh=round(projected_energy, 6),
        projected_savings_kwh=round(savings, 6),
        baseline_carbon_kg=data.baseline_carbon_kg,
        projected_carbon_kg=round(projected_carbon, 6),
        assumptions=assumptions,
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    return scenario


def list_scenarios(
    db: Session,
    user: User,
    server_id: uuid.UUID | None = None,
    skip: int = 0,
    limit: int = 50,
):
    query = (
        db.query(OptimizationScenario)
        .join(Server, OptimizationScenario.server_id == Server.id)
        .filter(Server.user_id == user.id)
    )
    if server_id:
        query = query.filter(OptimizationScenario.server_id == server_id)
    return (
        query.order_by(OptimizationScenario.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_scenario(db: Session, user: User, scenario_id: uuid.UUID) -> OptimizationScenario:
    scenario = (
        db.query(OptimizationScenario)
        .join(Server, OptimizationScenario.server_id == Server.id)
        .filter(OptimizationScenario.id == scenario_id, Server.user_id == user.id)
        .first()
    )
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return scenario


def delete_scenario(db: Session, user: User, scenario_id: uuid.UUID) -> None:
    scenario = get_scenario(db, user, scenario_id)
    db.delete(scenario)
    db.commit()