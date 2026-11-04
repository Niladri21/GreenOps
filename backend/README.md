# GreenOps Backend

This directory contains the backend services and REST APIs of GreenOps.

Responsible Member: Prasheel Kumar Singh
Technology: Python, FastAPI, PostgreSQL, SQLAlchemy, Pydantic

# Arcitecture Overview

React Frontend ──┐
├──► FastAPI (Uvicorn) ──► Routers ──► Services ──► Repositories ──► PostgreSQL
Monitoring Agent ┘ │ │
(API key) JWT / RBAC └──► ML Integration Layer ──► joblib models
CORS, logging, (ModelRegistry, loaded once at startup)
error handlers

# Folder Structure

greenops-backend/
├── app/
│ ├── main.py # app factory, lifespan (load models), CORS, routers
│ ├── core/
│ │ ├── config.py # pydantic-settings, reads .env
│ │ ├── security.py # password hashing, JWT, API-key check
│ │ ├── database.py # engine, SessionLocal, get_db
│ │ ├── logging.py
│ │ └── exceptions.py # custom exceptions + handlers
│ ├── models/ # one file per table group
│ ├── schemas/ # common.py (envelope), server.py, metric.py, ml.py ...
│ ├── repositories/
│ ├── services/
│ │ ├── auth_service.py
│ │ ├── server_service.py
│ │ ├── metric_service.py
│ │ ├── analytics_service.py
│ │ ├── recommendation_service.py
│ │ ├── sustainability_service.py
│ │ └── ml/
│ │ ├── registry.py # loads/caches models
│ │ ├── predictor.py # CPU forecast
│ │ ├── anomaly.py
│ │ └── classifier.py # clustering / workload class
│ ├── api/
│ │ ├── deps.py # get_db, get_current_user, require_role
│ │ └── routers/ # health, auth, servers, metrics, analytics, ml, recommendations, sustainability
│ └── ml_models/ # \*.joblib + manifest.json (git-ignored)
├── alembic/
├── tests/
├── requirements.txt
├── .env.example
├── alembic.ini
└── README.md

# Database Design

Users (id PK, name, email UNIQUE, hashed_password, role, created_at)

Servers (id PK, server_code UNIQUE, server_name, hostname, operating_system, status, created_at)
│
├──< ServerMetrics (id, server_id FK, cpu_usage, ram_usage, disk_usage,
│ network_in, network_out, timestamp)
│ INDEX (server_id, timestamp DESC)
├──< ModelPredictions (id, server_id FK, model_name, predicted_value, prediction_timestamp)
├──< AnomalyEvents (id, server_id FK, anomaly_score, severity, description, timestamp)
├──< ServerClusters (id, server_id FK, cluster_id, cluster_label, timestamp)
├──< OptimizationRecommendations (id, server_id FK, title, description, priority,
│ estimated_savings, approval_status, created_at, approved_by FK→Users, decided_at)
├──< EnergyEstimates (id, server_id FK, estimated_kwh, assumptions JSONB, timestamp)
└──< CarbonEstimates (id, server_id FK, estimated_emissions, carbon_intensity, timestamp)

ModelTrainingRuns (id, model_name, dataset_version, training_timestamp,
evaluation_metrics JSONB, model_version) -- no FK; metadata only

# API Contract

```{ "status": "success", "data": { }, "message": null }
{ "status": "error", "error": { "code": "MODEL_UNAVAILABLE", "message": "...", "details": null } }
```

# Api routes

Method Path Auth Notes
GET /api/health none App status, DB ping, number of models loaded
POST /api/auth/login, /register none / admin JWT access token
GET /api/auth/me JWT
GET /api/servers JWT Pagination and status filter
POST /api/servers admin / agent 201, 409 on duplicate
GET /api/servers/{server_id} JWT 404 if missing
POST /api/metrics agent key Single or batch; validates ranges (0–100 for percentages)
GET /api/metrics/{server_id} JWT from, to, limit
GET /api/analytics/overview JWT Fleet totals, average utilisation, idle servers, open anomalies
POST /api/ml/predict JWT CPU forecast, with prediction_horizon_minutes
POST /api/ml/detect-anomaly JWT Score and severity; persists an AnomalyEvent above threshold
POST /api/ml/classify JWT Cluster and label; persists to ServerClusters
GET /api/ml/status JWT Per-model: loaded, version, last training run, metrics
GET /api/recommendations JWT Filters: status, priority, server
POST /api/recommendations/{id}/approve admin / analyst 409 if already decided
POST /api/recommendations/{id}/reject admin / analyst Same rules
GET /api/sustainability/analytics JWT Energy, CO₂, trends, projected savings
