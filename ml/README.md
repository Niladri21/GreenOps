# GreenOps — Machine Learning Module

## Overview
The ML module analyzes infrastructure telemetry to identify unusual resource behavior, predict future resource utilization, and classify workload patterns. Its purpose is to provide intelligent insights that help GreenOps identify potential inefficiencies and support better carbon-aware optimization decisions.

- **Responsible Member**: Aarav Pandey (Member 4 — Machine Learning Developer)
- **Technology Stack**: Python 3.10+, Scikit-learn, Pandas, NumPy, Joblib, FastAPI, Pydantic, Statsmodels, Matplotlib

---

## 1. Core Responsibilities & Workflow

1. **Resource Utilization Forecasting** (`ml/models/forecasting/`): Predicts near-term (15-minute) CPU and RAM demands using Random Forest and persistence baselines to enable proactive carbon-aware autoscaling and power management.
2. **Anomaly Detection** (`ml/models/anomaly_detection/`): Identifies uncharacteristic workload spikes, memory leaks, and inefficient resource consumption patterns before they cause carbon and energy wastage using Isolation Forest.
3. **Workload Classification** (`ml/models/workload_classification/`): Classifies cloud telemetry into distinct workload regimes (e.g. idle, steady-low, compute-intensive, memory-intensive) using unsupervised K-Means clustering.
4. **FastAPI Serving & Inference** (`ml/api/`, `ml/inference/`): Exposes low-latency, schema-validated REST APIs (`/api/ml/status`, `/api/ml/predict`, `/api/ml/detect-anomaly`, `/api/ml/classify`) to the GreenOps Backend.

### ML Workflow Architecture

```text
Backend Telemetry
       │
       ▼
Data Ingestion & Adapters (AIClusterKPI / CODEF / Production Telemetry)
       │
       ▼
Feature Engineering (Windowing, Lags, Rolling Aggregations, Cyclical Encoded Time)
       │
       ├───────────────────────────────────────────┐
       ▼                                           ▼
15-min CPU/RAM Forecasting (Random Forest)    Anomaly Detection (Isolation Forest)
       │                                           │
       ▼                                           ▼
Workload Classification (K-Means Clustering)   Severity & Confidence Scoring
       │                                           │
       └─────────────────────┬─────────────────────┘
                             ▼
                 ML Inference Service (FastAPI)
                             │
                             ▼
         Structured, Validated Pydantic ML Output
                             │
                             ▼
             GreenOps Backend & Optimization Engines
```

---

## 2. Directory Structure & Component Roles

```text
ml/
├── README.md                      # ML module documentation & architectural guide
├── requirements.txt               # Python package dependencies for ML module
├── __init__.py                    # ML package entry point
│
├── data/                          # Data management subsystem
│   ├── README.md                  # Dataset placement guide & format specifications
│   ├── __init__.py
│   ├── raw/                       # Unprocessed benchmark datasets (git-ignored)
│   ├── processed/                 # Cleaned, normalized, and feature-ready datasets
│   ├── synthetic/                 # Synthetically generated traces for testing
│   └── adapters/                  # Ingestion loaders mapping raw benchmarks to GreenOps schema
│
├── features/                      # Feature engineering & transformation logic
│   ├── __init__.py
│   ├── anomaly_features.py        # Robust scaling, multi-metric anomaly features
│   └── time_series_features.py    # Lag, rolling statistics, cyclical time encodings
│
├── schemas/                       # Pydantic data schemas & validation models
│   ├── __init__.py
│   ├── telemetry.py               # Raw & standardized node/cluster telemetry records
│   ├── anomaly.py                 # Anomaly detection request/response & severity models
│   ├── forecasting.py             # CPU/RAM resource forecast models & horizons
│   ├── workload_classification.py # Cluster assignment & profile descriptions
│   └── api.py                     # Unified FastAPI request & response contracts
│
├── models/                        # Model definitions & architectures
│   ├── __init__.py
│   ├── anomaly_detection/         # Global & Node-Specific Isolation Forest detectors
│   ├── forecasting/               # Random Forest CPU/RAM forecasters & persistence baselines
│   └── workload_classification/   # Unsupervised K-Means clusterers & scalers
│
├── artifacts/                     # Serialized model weights & pipeline binaries (git-ignored)
│   ├── anomaly/                   # Saved Isolation Forest pipelines & metadata
│   ├── forecasting/               # Saved Random Forest models & forecasting metadata
│   └── workload_classification/   # Saved K-Means models, scalers & cluster profiles
│
├── evaluation/                    # Model evaluation & benchmarking
│   ├── __init__.py
│   ├── metrics/                   # Anomaly, forecasting (MAE/RMSE/MAPE), and clustering metrics
│   ├── plots/                     # Generated evaluation plots
│   └── reports/                   # Performance reports and markdown benchmark summaries
│
├── inference/                     # Production inference predictors
│   ├── __init__.py
│   ├── anomaly_predictor.py       # Isolation Forest batch & real-time predictor
│   ├── forecasting_predictor.py   # CPU RF + RAM persistence/RF forecaster
│   └── workload_predictor.py      # K-Means clustering predictor & regime classifier
│
├── api/                           # FastAPI serving layer (Phase 5)
│   ├── __init__.py
│   ├── main.py                    # FastAPI application factory & Uvicorn single-worker runner
│   ├── dependencies.py            # Model registry, lifespan loading, error classification
│   └── routes/
│       └── ml_routes.py           # REST endpoints (/status, /predict, /detect-anomaly, /classify)
│
├── training/                      # Training workflows & automation
│   ├── __init__.py
│   └── pipelines/                 # Training scripts for anomaly, forecasting, and clustering
│
├── scripts/                       # Preprocessing and inspection scripts
│   ├── __init__.py
│   ├── preprocess_all.py          # Preprocessing pipeline runner
│   ├── inspect_datasets.py        # Dataset discovery & schema inspection
│   └── deep_investigation.py      # Telemetry deep-dive & distribution analysis
│
└── tests/                         # Comprehensive unit & integration test suite
    ├── __init__.py
    ├── run_tests.py               # Phase 1 test runner
    ├── test_adapters.py           # Ingestion adapters tests
    ├── test_features.py           # Feature engineering tests
    ├── test_anomaly_detection.py  # Isolation Forest tests
    ├── test_node_specific_isolation_forest.py # Node-specific detection tests
    ├── test_forecasting.py        # CPU & RAM forecasting tests
    ├── test_workload_clustering.py# K-Means clustering tests
    └── test_ml_api.py             # FastAPI serving layer & contract tests
```

---

## 3. Expected Structured Output

The ML module returns strictly-typed Pydantic responses:

- **Resource Forecasting (`/api/ml/predict`)**:
  - `cpu_utilization_forecast_pct`: Predicted 15-minute ahead CPU utilization (%)
  - `predicted_ram_used_gib`: Predicted 15-minute ahead RAM used (GiB, persistence default)
  - `forecast_horizon_minutes`: Horizon length (15 minutes)
  - `latest_measured_cpu_pct` & `latest_measured_ram_gib`: Context telemetry anchors
  - `cpu_model_version` & `ram_model_version`: Tracked model artifact versions

- **Anomaly Detection (`/api/ml/detect-anomaly`)**:
  - `is_anomaly`: Binary flag (0 = normal, 1 = anomalous)
  - `anomaly_score`: Continuous anomaly score [0.0, 1.0]
  - `severity`: Normalized level (`normal`, `low`, `medium`, `high`, `critical`)
  - `supporting_kpis`: Telemetry snapshot supporting the diagnostic
  - `model_mode`: `global` (default) or `node_specific_experimental`

- **Workload Classification (`/api/ml/classify`)**:
  - `cluster_id`: Assigned K-Means cluster index
  - `descriptive_label`: Profile name (e.g., `Low CPU / Low RAM (Steady)`, `High CPU / High RAM`)
  - `centroid_distance`: Distance to assigned cluster centroid
  - `is_outlier`: Flag indicating distance exceeds p99 validation threshold

---

## 4. Setup & Installation

```bash
# 1. Navigate to the ML directory
cd ml

# 2. Create and activate a virtual environment
python -m venv .venv

# Windows PowerShell:
.venv\Scripts\Activate.ps1

# Linux / macOS:
source .venv/bin/activate

# 3. Install required dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### Running Tests

```bash
# Run Phase 1 adapter and feature tests:
python ml/tests/run_tests.py

# Run Phases 2-5 model, forecasting, clustering, and API tests:
python -m unittest ml.tests.test_anomaly_detection ml.tests.test_node_specific_isolation_forest ml.tests.test_forecasting ml.tests.test_workload_clustering ml.tests.test_ml_api -v
```

### Starting the ML Inference API (Port 8001)

```bash
uvicorn ml.api.main:app --host 127.0.0.1 --port 8001 --workers 1
```

---

## 5. Team Safety & Version Control Guidelines

- **Zero Impact on Teammates**: All ML code, models, and artifacts reside strictly in `ml/`. Teammates working on `backend/`, `frontend/`, `monitoring/`, or `optimization/` can develop independently without dependency conflicts.
- **Git Ignore Safeguards**: The 7 required production model artifacts (~8.75 MB total) are tracked via `ml/.gitignore` so fresh clones start healthy immediately. Raw dataset files in `ml/data/raw/`, optional experimental weights, and bulky evaluation dumps remain git-ignored. Directory structures are maintained via `.gitkeep`.
- **API Contracts**: All request/response contracts conform to Pydantic schemas in `ml/schemas/api.py`, ensuring seamless integration with the GreenOps Backend.
- **Development Guidelines**: Maintain consistent metric units (GiB, %, Mbps) and chronological ordering. Evaluate models against baselines, never train during inference, and reject invalid or stale telemetry gracefully.

---

## 6. Integration Dependencies

- **Monitoring**: Collects node and container telemetry, forwarded via the Backend.
- **Backend**: Validates incoming telemetry, orchestrates requests to the ML FastAPI layer, and persists ML insights.
- **Optimization**: Consumes forecasts, anomaly scores, and workload classifications to recommend carbon-aware scheduling and node rightsizing.
- **Frontend**: Visualizes resource utilization forecasts, anomaly alerts, and active workload cluster distribution.
