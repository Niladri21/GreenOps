# GreenOps Backend Module

This directory contains the backend services and REST APIs of GreenOps.

Responsible Member: Prasheel Kumar Singh
Technology: Python, FastAPI, PostgreSQL, SQLAlchemy, Pydantic
The Backend module acts as the central orchestrator of GreenOps. It receives telemetry from cloud and on-premises collectors, validates and stores data, communicates with ML and Optimization modules, and exposes REST APIs to the frontend.

**Assigned Member:** Member 2 — Backend Developer and Integration Coordinator

## Technology Stack

- Python
- FastAPI
- PostgreSQL
- SQLAlchemy
- Pydantic
- Alembic
- Uvicorn

## Folder Structure

```text
backend/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   └── v1/
│   │       ├── infrastructure.py
│   │       ├── monitoring.py
│   │       ├── ml.py
│   │       ├── optimization.py
│   │       ├── sustainability.py
│   │       └── scenarios.py
│   ├── schemas/
│   ├── models/
│   ├── services/
│   ├── database/
│   ├── security/
│   ├── integrations/
│   └── tests/
├── migrations/
├── requirements.txt
└── README.md
```

## Core Responsibilities

1. **API Development:** Build REST APIs using FastAPI.
2. **Telemetry Ingestion:** Receive and validate telemetry from monitoring collectors.
3. **Database Management:** Maintain PostgreSQL as the central data store.
4. **Resource Registry:** Maintain infrastructure resource information.
5. **Module Integration:** Connect Monitoring, ML, and Optimization modules.
6. **Security:** Implement authentication, authorization, and tenant isolation.
7. **Approval Workflow:** Manage recommendation approvals and audit logs.

## Database Ownership

The Backend is the sole owner of the PostgreSQL database.

Other modules must not independently connect to PostgreSQL. They should exchange data through defined interfaces and backend APIs.

Suggested database tables:

- organizations
- users
- provider_connections
- resources
- telemetry
- ml_insights
- recommendations
- energy_records
- carbon_records
- scenario_results
- audit_logs

## API Structure

| Endpoint                 | Purpose                     |
| ------------------------ | --------------------------- |
| `/api/v1/infrastructure` | Resource inventory          |
| `/api/v1/monitoring`     | Telemetry and monitoring    |
| `/api/v1/ml`             | ML predictions and insights |
| `/api/v1/optimization`   | Recommendations             |
| `/api/v1/sustainability` | Energy and carbon data      |
| `/api/v1/scenarios`      | Scenario simulations        |

## Setup

```bash
cd backend
python -m venv venv
```

Activate the environment:

Windows:

```bash
venv\Scripts\activate
```

Linux/macOS:

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the server:

```bash
uvicorn app.main:app --reload
```

API documentation:

- `http://localhost:8000/docs`
- `http://localhost:8000/redoc`

## Development Guidelines

- Use Pydantic schemas for request and response validation.
- Keep business logic inside `services/`.
- Keep API routes inside `api/v1/`.
- Use SQLAlchemy for database operations.
- Store secrets in environment variables.
- Use UTC timestamps.
- Scope records by organization.
- Maintain API compatibility with all modules.
- Add tests for important endpoints and services.

## Integration Dependencies

- Monitoring: telemetry ingestion.
- ML: forecasts, anomalies, and workload classifications.
- Optimization: recommendations and sustainability calculations.
- Frontend: API responses and dashboard data.

## Expected Outcome

A secure and centralized backend that connects every GreenOps module and manages the platform's data lifecycle.
