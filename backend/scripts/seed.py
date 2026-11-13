from datetime import datetime, timedelta, timezone

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import *  # noqa: F401,F403  (registers all models)
from app.models.anomaly_event import AnomalyEvent
from app.models.carbon_estimate import CarbonEstimate
from app.models.energy_estimate import EnergyEstimate
from app.models.model_prediction import ModelPrediction
from app.models.model_training_run import ModelTrainingRun
from app.models.optimization_recommendation import OptimizationRecommendation
from app.models.optimization_scenario import OptimizationScenario
from app.models.server import Server
from app.models.server_metric import ServerMetric
from app.models.user import User

DEMO_PASSWORD = "Demo@12345"


def get_or_create_user(db, name, email, role):
    user = db.query(User).filter(User.email == email).first()
    if user:
        return user
    user = User(name=name, email=email, password_hash=hash_password(DEMO_PASSWORD))
    user.role = role
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def main():
    db = SessionLocal()
    try:
        admin = get_or_create_user(db, "Admin", "admin@greenops.local", "admin")
        demo = get_or_create_user(db, "Demo User", "demo@greenops.local", "user")

        if db.query(Server).filter(Server.user_id == demo.id).count() > 0:
            print("Seed data already exists. Nothing to do.")
            return

        servers = [
            Server(user_id=demo.id, server_name="web-01", hostname="web-01.local",
                   operating_system="Ubuntu 22.04", environment="production", status="online"),
            Server(user_id=demo.id, server_name="db-01", hostname="db-01.local",
                   operating_system="Debian 12", environment="cloud", status="online"),
            Server(user_id=demo.id, server_name="dev-01", hostname="dev-01.local",
                   operating_system="Windows 11", environment="local", status="offline"),
        ]
        db.add_all(servers)
        db.commit()
        for s in servers:
            db.refresh(s)

        now = datetime.now(timezone.utc)
        cpu_levels = {0: 72, 1: 55, 2: 12}
        first_metric = None
        for idx, server in enumerate(servers):
            for h in range(24):
                metric = ServerMetric(
                    server_id=server.id,
                    timestamp=now - timedelta(hours=h),
                    cpu_usage=min(100, cpu_levels[idx] + (h % 6) * 3),
                    memory_usage=50 + (h % 5) * 4,
                    disk_usage=40 + idx * 10,
                    network_upload_mbps=5 + h % 4,
                    network_download_mbps=20 + h % 7,
                    source="simulated",
                )
                db.add(metric)
                if first_metric is None:
                    first_metric = metric
        db.commit()

        web, db_server, dev = servers

        db.add(AnomalyEvent(server_id=web.id, metric_name="cpu", observed_value=97.2,
                            anomaly_score=0.91, severity="high", status="new"))
        db.add(AnomalyEvent(server_id=db_server.id, metric_name="disk", observed_value=88.0,
                            anomaly_score=0.74, severity="medium", status="reviewed"))

        energy_rows = []
        for server, avg in ((web, 220), (db_server, 180), (dev, 60)):
            energy = EnergyEstimate(
                server_id=server.id, average_power_watts=avg, idle_power_watts=50,
                max_power_watts=350, duration_hours=24,
                energy_kwh=round(avg * 24 / 1000 * 1.5, 6), pue=1.5,
                calculation_method="average_power_x_duration",
            )
            db.add(energy)
            energy_rows.append((server, energy))
        db.commit()

        for server, energy in energy_rows:
            db.refresh(energy)
            db.add(CarbonEstimate(
                server_id=server.id, energy_estimate_id=energy.id,
                carbon_intensity=700, energy_kwh=energy.energy_kwh,
                carbon_emissions_kg=round(energy.energy_kwh * 700 / 1000, 6),
                region="India",
            ))

        db.add(OptimizationRecommendation(
            server_id=dev.id, recommendation_type="rightsizing",
            title="Downsize dev-01", description="CPU stays below 15% all day.",
            priority="high", estimated_energy_saving_kwh=1.2,
            estimated_carbon_saving_kg=0.84, approval_status="pending",
            evidence={"avg_cpu": 12},
        ))
        db.add(OptimizationScenario(
            server_id=web.id, scenario_name="Scale down at night",
            baseline_energy_kwh=7.92, projected_energy_kwh=5.94,
            projected_savings_kwh=1.98, baseline_carbon_kg=5.544,
            projected_carbon_kg=4.158, assumptions={"reduction_percent": 25},
        ))

        run = db.query(ModelTrainingRun).filter(
            ModelTrainingRun.model_name == "cpu-forecaster",
            ModelTrainingRun.model_version == "v1",
        ).first()
        if not run:
            run = ModelTrainingRun(
                model_name="cpu-forecaster", model_version="v1", dataset_size=5000,
                evaluation_metrics={"mae": 3.2, "rmse": 4.1}, status="completed",
            )
            db.add(run)
            db.commit()
            db.refresh(run)

        db.add(ModelPrediction(server_id=web.id, model_run_id=run.id,
                               prediction_type="forecast", predicted_cpu=76.5,
                               target_timestamp=now + timedelta(hours=1), confidence=0.87))
        db.add(ModelPrediction(server_id=dev.id, model_run_id=run.id,
                               prediction_type="cluster", cluster_label="underutilized",
                               confidence=0.92))
        db.commit()

        print("Seed complete.")
        print(f"Demo login:  demo@greenops.local / {DEMO_PASSWORD}")
        print(f"Admin login: admin@greenops.local / {DEMO_PASSWORD}")
    finally:
        db.close()


if __name__ == "__main__":
    main()