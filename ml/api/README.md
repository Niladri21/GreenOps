# GreenOps ML FastAPI Serving Layer (Phase 5)

Thin FastAPI inference service exposing Phase 2–4 ML models inside `ml/api/` without duplicating model or feature engineering logic.

## Running Locally (8 GB RAM, CPU-Only Safe)

Run from the repository root using **1 worker** so scikit-learn models are loaded once into memory:

```bash
uvicorn ml.api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Or run the module entrypoint:

```bash
python -m ml.api.main
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

## Environment Configuration (`os.getenv`)

Experimental models are **disabled by default** and isolated so missing or corrupted experimental files never affect default endpoints:

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `GREENOPS_ENABLE_EXPERIMENTAL_NODE_IF` | `false` | Enables `mode="node_specific_experimental"` on `/api/ml/detect-anomaly` |
| `GREENOPS_ENABLE_EXPERIMENTAL_RAM_RF` | `false` | Enables `ram_strategy="random_forest"` on `/api/ml/predict` |
| `GREENOPS_ANOMALY_MODEL_PATH` | `ml/artifacts/anomaly/isolation_forest_pipeline.joblib` | Override global anomaly detector path |
| `GREENOPS_NODE_ANOMALY_MODEL_PATH` | `ml/artifacts/anomaly/node_specific/node_specific_isolation_forest.joblib` | Override experimental node-specific detector path |
| `GREENOPS_CPU_FORECAST_MODEL_PATH` | `ml/artifacts/forecasting/cpu_forecaster.joblib` | Override CPU Random Forest artifact path |
| `GREENOPS_RAM_FORECAST_MODEL_PATH` | `ml/artifacts/forecasting/ram_forecaster.joblib` | Override experimental RAM Random Forest artifact path |
| `GREENOPS_FORECAST_METADATA_PATH` | `ml/artifacts/forecasting/forecasting_metadata.json` | Override forecasting metadata path |
| `GREENOPS_KMEANS_MODEL_PATH` | `ml/artifacts/workload_classification/kmeans_model.joblib` | Override K-Means clusterer path |
| `GREENOPS_KMEANS_SCALER_PATH` | `ml/artifacts/workload_classification/scaler.joblib` | Override K-Means `StandardScaler` path |
| `GREENOPS_KMEANS_METADATA_PATH` | `ml/artifacts/workload_classification/clustering_metadata.json` | Override clustering metadata path |

## Endpoints & Unit Contracts

1. **`GET /api/ml/status`** — Always reachable (`200 OK`); reports `status="healthy"` when all defaults are loaded or `"degraded"` otherwise, alongside actual default and experimental load status.
2. **`POST /api/ml/predict`** — Predicts 15 minutes ahead (`cpu_utilization_pct` in `%`, `mem_used_gib` in `GiB`). Uses CPU Random Forest + RAM **persistence** baseline by default; accepts `cpu_utilization_pct > 100.0`; requires `>= 300s` continuous history without stale trailing gaps.
3. **`POST /api/ml/detect-anomaly`** — Scores node KPI observations (`cpu_utilization_pct` `[0, 100]`, **`mem_available_gb` in GB**, `disk_io_wait`, `net_in_mbps`) using the preserved global Isolation Forest by default.
4. **`POST /api/ml/classify`** — Assigns unsupervised K-Means workload clusters (`mem_used_gib` in `GiB`, `cpu_utilization_pct >= 0.0` allowing `> 100%`, requires `>= 300s` continuous history). With `return_history=true`, returns predictions **strictly for usable post-warmup timestamps** preserving exact timestamp correspondence.

## Error Semantics

- **`422 Unprocessable Entity`**: Schema violations or invalid/non-finite/negative telemetry values (`cpu > 100` on anomaly endpoint, blank `node_id`).
- **`400 Bad Request`**: Insufficient (`< 300s`) or stale-tail telemetry history, incompatible sampling cadence, or requesting a disabled experimental feature.
- **`503 Service Unavailable`**: Required default model (or enabled + requested experimental model) unavailable or failed startup load.

