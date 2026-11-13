# GreenOps Backend

A FastAPI and PostgreSQL backend for monitoring server infrastructure,
estimating energy use and carbon emissions, simulating savings, and tracking
optimization recommendations and ML outputs.

The backend is the only module that connects to the PostgreSQL database. Other
modules exchange data with it through the REST API.

**Author:** <your name> | **Course/Submission:** CAA project, <date>

---

## Features

- JWT authentication (register, login, current user) with bcrypt password hashing
- Per-user data isolation: every query is scoped to the logged-in user's servers
- Server inventory with validation and duplicate-hostname protection
- Metric ingestion (CPU, memory, disk, network) and anomaly tracking
- Server-side energy (kWh) and carbon (kg CO2) calculation with a summary endpoint
- Optimization recommendations with an approve/reject workflow
- What-if scenarios with computed projected savings
- ML training runs (admin only) and predictions (forecast and cluster)
- Consistent response format and global error handling
- Alembic migrations for all schema changes

## Tech stack

| Area       | Tool           |
| ---------- | -------------- |
| Framework  | FastAPI        |
| Database   | PostgreSQL     |
| ORM        | SQLAlchemy 2.0 |
| Migrations | Alembic        |
| Validation | Pydantic       |
| Auth       | JWT, bcrypt    |
| Server     | Uvicorn        |

## Project structure

```
backend/
  alembic/            migration scripts
  app/
    api/
      deps.py         auth dependency (get_current_user)
      routers/        auth, health, infrastructure, monitoring,
                      sustainability, optimization, scenarios, ml
    core/             config, database session, security helpers
    models/           SQLAlchemy models (tables)
    repositories/     data-access helpers
    schemas/          Pydantic request/response models
    services/         business logic
    main.py           app creation, middleware, routers
  scripts/seed.py     demo data
  alembic.ini
  requirements.txt
  .env.example
```

Layers: **router** (HTTP) calls **service** (logic and rules), which uses
**models** (database). **Schemas** validate input and shape output.

## Setup

### Prerequisites

Python 3.11+ and PostgreSQL installed and running.

### Steps

1. Create the database and user in PostgreSQL (pgAdmin or psql):
   ```sql
   CREATE USER greenops_user WITH PASSWORD 'your_password';
   CREATE DATABASE greenops_db OWNER greenops_user;
   ```
   Run each statement separately.
2. Create and activate a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # macOS/Linux
   ```
3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and fill in your values.
   If the password contains special characters, URL-encode them (`@` becomes `%40`).
5. Create the tables:
   ```
   alembic upgrade head
   ```
6. (Optional) Load demo data:
   ```
   python -m scripts.seed
   ```
7. Start the server from the `backend/` folder:
   ```
   uvicorn app.main:app --reload
   ```
8. Open the interactive docs at http://127.0.0.1:8000/docs

## Environment variables

| Variable                    | Purpose                      |
| --------------------------- | ---------------------------- |
| DATABASE_URL                | PostgreSQL connection string |
| SECRET_KEY                  | Key used to sign JWT tokens  |
| ALGORITHM                   | JWT algorithm (HS256)        |
| ACCESS_TOKEN_EXPIRE_MINUTES | Token lifetime               |

Never commit `.env`. Only `.env.example` is committed.

## Authentication

1. `POST /api/auth/register` with name, email, password. New users get the `user` role.
2. `POST /api/auth/login` returns an `access_token`.
3. Send it on every protected request: `Authorization: Bearer <token>`.
4. In `/docs`, click **Authorize** and paste the token.

## API overview

Note: auth is at `/api/auth`; the other groups are under `/api/v1`.
Adjust this table if you moved auth to `/api/v1/auth`.

### Health and auth

| Method | Path               | Purpose                     |
| ------ | ------------------ | --------------------------- |
| GET    | /api/health        | Service and database status |
| POST   | /api/auth/register | Create an account           |
| POST   | /api/auth/login    | Get an access token         |
| GET    | /api/auth/me       | Current user                |

### Infrastructure (`/api/v1/infrastructure`)

| Method | Path          | Purpose                      |
| ------ | ------------- | ---------------------------- |
| GET    | /servers      | List your servers            |
| POST   | /servers      | Create a server              |
| GET    | /servers/{id} | Get one server               |
| PATCH  | /servers/{id} | Update a server              |
| DELETE | /servers/{id} | Delete a server and its data |

### Monitoring (`/api/v1/monitoring`)

| Method | Path                         | Purpose                                   |
| ------ | ---------------------------- | ----------------------------------------- |
| POST   | /metrics                     | Record a metric                           |
| GET    | /servers/{id}/metrics        | List metrics for a server                 |
| GET    | /servers/{id}/metrics/latest | Latest metric                             |
| GET    | /anomalies                   | List anomalies (filter by server, status) |
| POST   | /anomalies                   | Record an anomaly                         |
| PATCH  | /anomalies/{id}              | Change anomaly status                     |

### Sustainability (`/api/v1/sustainability`)

| Method | Path     | Purpose                               |
| ------ | -------- | ------------------------------------- |
| POST   | /energy  | Record energy (kWh is calculated)     |
| GET    | /energy  | List energy estimates                 |
| POST   | /carbon  | Record carbon from an energy estimate |
| GET    | /carbon  | List carbon estimates                 |
| GET    | /summary | Totals per server and overall         |

### Optimization (`/api/v1/optimization`)

| Method | Path                  | Purpose                           |
| ------ | --------------------- | --------------------------------- |
| POST   | /recommendations      | Create (starts as pending)        |
| GET    | /recommendations      | List (filter by status, priority) |
| GET    | /recommendations/{id} | Get one                           |
| PATCH  | /recommendations/{id} | Approve or reject                 |
| DELETE | /recommendations/{id} | Delete                            |

### Scenarios (`/api/v1/scenarios`)

| Method | Path  | Purpose                                        |
| ------ | ----- | ---------------------------------------------- |
| POST   | /     | Create a what-if scenario (savings calculated) |
| GET    | /     | List scenarios                                 |
| GET    | /{id} | Get one                                        |
| DELETE | /{id} | Delete                                         |

### ML (`/api/v1/ml`)

| Method | Path                                | Access              |
| ------ | ----------------------------------- | ------------------- |
| POST   | /training-runs                      | Admin               |
| PATCH  | /training-runs/{id}                 | Admin               |
| GET    | /training-runs, /training-runs/{id} | Any logged-in user  |
| POST   | /predictions                        | Owner of the server |
| GET    | /predictions                        | Owner of the server |
| GET    | /servers/{id}/predictions/latest    | Owner of the server |

## Calculations

- Energy: `energy_kwh = average_power_watts x duration_hours / 1000`,
  multiplied by `pue` when provided.
- Carbon: `carbon_emissions_kg = energy_kwh x carbon_intensity / 1000`,
  where intensity is in gCO2 per kWh.
- Scenario: `projected = baseline x (1 - reduction_percent / 100)`.

## Response format

Success:

```json
{ "status": "success", "data": {}, "message": "..." }
```

Error:

```json
{
  "status": "error",
  "error": { "code": "...", "message": "...", "details": null }
}
```

Common codes: 400 bad request, 401 not authenticated, 403 not allowed,
404 not found, 409 conflict, 422 validation failed.

## Database

Tables: users, servers, server_metrics, anomaly_events, energy_estimates,
carbon_estimates, optimization_recommendations, optimization_scenarios,
model_training_runs, model_predictions, audit_logs, system_settings.
Constraints (CHECK, UNIQUE, foreign keys with cascade) enforce data rules in
the database as well as in the API.

Migration commands:
| Command | Use |
|---|---|
| `alembic revision --autogenerate -m "msg"` | Create a migration from model changes |
| `alembic upgrade head` | Apply migrations |
| `alembic downgrade -1` | Undo the last migration |
| `alembic current` | Show the current version |

Rule: change a model, generate a migration, review it, upgrade. Never edit
tables by hand.

## Demo accounts (after seeding)

| Email                | Role  | Password   |
| -------------------- | ----- | ---------- |
| demo@greenops.local  | user  | Demo@12345 |
| admin@greenops.local | admin | Demo@12345 |

## Troubleshooting

| Problem                               | Fix                                                    |
| ------------------------------------- | ------------------------------------------------------ |
| `alembic` or `uvicorn` not recognized | Activate the venv                                      |
| Could not import module "main"        | Run `uvicorn app.main:app` from `backend/`             |
| password authentication failed        | Check `DATABASE_URL` and URL-encode special characters |
| `relation does not exist`             | Run `alembic upgrade head`                             |
| Table already defined                 | A model class is duplicated in two files               |
| 500 error with no detail              | The traceback is in the uvicorn terminal               |
| 401 in /docs                          | Log in again and click Authorize                       |

## Not implemented yet

- `organizations` and `provider_connections` tables from the original design
- Automatic audit-log writing from the routes
- Automated tests
