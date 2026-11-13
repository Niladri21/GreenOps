# GreenOps ML Module — Integration Handover Documentation

**Author:** Aarav Pandey (Member 4 — Machine Learning Engineer)  
**Target Audience:** Team Leader, Backend Engineers, System Integrators  
**Module:** Machine Learning (`ml/`)  
**Status:** Complete, Verified, & Regression-Tested (49/49 Tests Passing)  
**Date:** November 13, 2026  
**Default Serving Port:** `8001`  
**Verified Environment:** Python 3.13.7 (Supports Python 3.10 – 3.13)  

---

## Table of Contents
1. [Project Overview](#1-project-overview)
2. [Architecture Overview](#2-architecture-overview)
3. [Environment Setup](#3-environment-setup)
4. [API Endpoint Reference](#4-api-endpoint-reference)
5. [Important Telemetry Schema Differences](#5-important-telemetry-schema-differences)
6. [Model Details](#6-model-details)
7. [Model Evaluation Summary](#7-model-evaluation-summary)
8. [Model Artifact Inventory](#8-model-artifact-inventory)
9. [Experimental Features & Environment Variables](#9-experimental-features--environment-variables)
10. [Error Handling & Operational Behaviour](#10-error-handling--operational-behaviour)
11. [Integration Checklist for the Team Leader](#11-integration-checklist-for-the-team-leader)
12. [Known Limitations & Recommendations](#12-known-limitations--recommendations)
13. [Ownership & Handover Boundary](#13-ownership--handover-boundary)

---

## 1. Project Overview

### Purpose
The GreenOps Machine Learning (`ml/`) module provides intelligent telemetry analysis for cloud and data-center infrastructure. Its goal is to analyze infrastructure time-series metrics to identify anomalous behavior, predict future resource requirements, and classify workload behaviors into operational regimes. These insights enable downstream optimization components to schedule jobs efficiently, rightsize nodes, and reduce overall carbon and energy footprints.

### Core ML Capabilities
1. **Anomaly Detection**: Evaluates node telemetry in real time using an unsupervised Isolation Forest pipeline to detect abnormal utilization spikes, unusual disk wait states, or memory leaks before they lead to degraded system performance or wasteful energy consumption.
2. **Resource Forecasting**: Generates 15-minute-ahead forecasts of CPU utilization (using a trained Random Forest Regressor) and RAM consumption (using a low-overhead, high-reliability persistence baseline).
3. **Workload Classification**: Groups continuous historical observation windows into operational clusters using an unsupervised K-Means model to characterize whether a node is idle, running steady compute services, or executing intensive batch pipelines.

### Module Responsibilities vs. Non-Responsibilities
* **What the ML Module Handles:**
  * Telemetry validation, type-checking, and range enforcement.
  * In-memory feature engineering (lags, rolling aggregates, cyclical time, scaling).
  * Fast, stateless inference served over a dedicated REST API (`ml/api/`).
  * Model artifact versioning, metadata tracking, and error sanitization.
* **What the ML Module DOES NOT Handle:**
  * **No Direct Infrastructure Actions**: The ML module provides *predictions* and *classifications*. It **does not independently perform infrastructure optimization, VM rightsizing, pod scaling, or resource allocation**.
  * **No Telemetry Scraping**: It does not directly interface with Prometheus, Node Exporter, or cloud APIs; the backend/monitoring service must feed normalized telemetry into the ML API.
  * **No Real-Time Training**: The ML API is strictly an *inference service*. It never calls `.fit()` or updates model weights during execution.

---

## 2. Architecture Overview

### Inference Flow
The ML serving pipeline follows a strictly sequential, fail-safe path:

```text
Incoming Telemetry (JSON)
       │
       ▼
1. Pydantic Schema Validation (ml/schemas/api.py)
   ├── Check required fields, numerical bounds, finite values
   └── Returns HTTP 422 immediately if malformed
       │
       ▼
2. Telemetry History & Semantic Validation (ml/api/dependencies.py)
   ├── Verifies sampling cadence (5s - 300s) and history span (>= 300s)
   ├── Checks for stale trailing observations (> 300s old)
   └── Returns HTTP 400 if history is invalid
       │
       ▼
3. Feature Engineering & Preprocessing (ml/features/, ml/inference/)
   ├── Calculates lags, rolling statistics, cyclical time encodings
   └── Applies saved Scikit-learn scalers (RobustScaler, StandardScaler)
       │
       ▼
4. Model Inference (ml/artifacts/)
   ├── Scikit-learn models loaded in memory at startup (Zero training at runtime)
   └── Bounded output calculations
       │
       ▼
5. Structured Pydantic Response
   └── Returns sanitized, schema-validated JSON payload
```

### Inference Architecture Diagram

```mermaid
flowchart TD
    subgraph Client["Backend / Monitoring Layer"]
        A["Normalized Node Telemetry"]
    end

    subgraph API["GreenOps ML API (Port 8001, FastAPI)"]
        B["FastAPI Route Handlers (/api/ml)"]
        C["Pydantic Validation Layer (ml/schemas/api.py)"]
        D["Telemetry History & Cadence Guard"]
        
        subgraph Inference["Inference Orchestration (ml/inference/)"]
            E["Feature Transforms (Lags, Rolls, Scalers)"]
            F["In-Memory Model Evaluator"]
            G["Response Formatter & Error Sanitizer"]
        end
    end

    subgraph Artifacts["Production Model Artifacts (ml/artifacts/)"]
        H[("Isolation Forest Pipeline (.joblib)")]
        I[("CPU Forecaster (.joblib)")]
        J[("K-Means & Scaler (.joblib)")]
        K["RAM Persistence Engine (In-Memory)"]
    end

    A -->|"HTTP POST"| B
    B --> C
    C -->|"Valid Types"| D
    C -.->|"Validation Error"| R422["HTTP 422 Unprocessable"]
    D -->|"Valid Buffer"| E
    D -.->|"Invalid Span/Gap"| R400["HTTP 400 Bad Request"]
    E --> F
    H -.-> F
    I -.-> F
    J -.-> F
    K -.-> F
    F --> G
    G -->|"HTTP 200 JSON"| A
```

### Offline Training vs. Online Inference Separation
* **Offline Training (`ml/training/pipelines/`)**: Heavy, multi-step scripts that ingested raw historical benchmark datasets (`AIClusterKPI`, `CODEF`), trained models, computed evaluation splits, and serialized weights to `ml/artifacts/`.
* **Online Inference (`ml/inference/`, `ml/api/`)**: Lightweight, self-contained serving modules that unpickle pre-trained `.joblib` pipelines and run single-pass array computations. **Raw training datasets are never required for inference.**

---

## 3. Environment Setup

The ML module is designed to run locally or containerized with minimal resource overhead (~150 MB RAM at idle; 1 CPU core sufficient).

### Prerequisites
* **Python**: Python 3.10 to 3.13 supported (**Python 3.13.7 verified** in clean-room testing).
* **Network**: Loopback or local network access to port `8001`.

### Setup Instructions

#### Step 1: Create and Activate Virtual Environment
```bash
# Clone the repository and enter the root directory
cd GreenOps

# Windows PowerShell:
python -m venv .venv
.venv\Scripts\Activate.ps1

# Linux / macOS:
python3 -m venv .venv
source .venv/bin/activate
```

#### Step 2: Install ML Dependencies
```bash
python -m pip install --upgrade pip
pip install -r ml/requirements.txt
```
*(Dependencies installed: `numpy`, `pandas`, `scikit-learn`, `joblib`, `fastapi`, `pydantic`, `uvicorn`, `httpx`).*

#### Step 3: Start the ML Inference API
The ML service is configured to bind to port **`8001`** to avoid conflicts with backend services running on port `8000`:
```bash
# Recommended command (Single-worker execution):
uvicorn ml.api.main:app --host 127.0.0.1 --port 8001 --workers 1

# Alternative direct module execution:
python -m ml.api.main
```

#### Step 4: Verify Service Health & Documentation
* **Service Base URL**: `http://127.0.0.1:8001`
* **Interactive Swagger UI**: `http://127.0.0.1:8001/docs`
* **ReDoc Documentation**: `http://127.0.0.1:8001/redoc`
* **CLI Health Check**:
  ```bash
  curl http://127.0.0.1:8001/api/ml/status
  ```

---

## 4. API Endpoint Reference

All ML endpoints reside under the `/api/ml` prefix.

---

### Endpoint 1: Health & Model Status
* **Route:** `GET /api/ml/status`
* **Purpose:** Reports uptime, overall operational status (`healthy` vs `degraded`), runtime parameters, and individual load/artifact status for all default and experimental models.
* **HTTP Status Codes:**
  * `200 OK`: Always returned (even in degraded states, allowing monitoring systems to inspect component breakdowns).

#### Request Example
No request body or headers required.

#### Response Example
```json
{
  "service": "greenops-ml-api",
  "status": "healthy",
  "runtime": {
    "recommended_workers": 1,
    "experimental_node_if_enabled": false,
    "experimental_ram_rf_enabled": false
  },
  "models": {
    "anomaly_detection": {
      "loaded": true,
      "artifact_available": true,
      "default_mode": "global_isolation_forest",
      "model_version": "isolation-forest-global-v1.0.0",
      "experimental_enabled": false,
      "experimental_available": false,
      "experimental_loaded": false,
      "error": null,
      "experimental_error": null,
      "details": {}
    },
    "forecasting": {
      "loaded": true,
      "artifact_available": true,
      "default_mode": "cpu_random_forest_plus_ram_persistence",
      "model_version": "rf-cpu-v1.0.0",
      "experimental_enabled": false,
      "experimental_available": false,
      "experimental_loaded": false,
      "error": null,
      "experimental_error": null,
      "details": {
        "ram_strategy_default": "persistence",
        "ram_persistence_version": "persistence-baseline-v1.0.0",
        "horizon_minutes": 15
      }
    },
    "workload_classification": {
      "loaded": true,
      "artifact_available": true,
      "default_mode": "unsupervised_kmeans",
      "model_version": "kmeans-v1.0.0",
      "experimental_enabled": false,
      "experimental_available": false,
      "experimental_loaded": false,
      "error": null,
      "experimental_error": null,
      "details": {
        "n_clusters": 3,
        "validation_p99_centroid_distance": 12.42
      }
    }
  }
}
```

---

### Endpoint 2: Resource Forecasting (15-Minute Ahead)
* **Route:** `POST /api/ml/predict`
* **Purpose:** Generates 15-minute-ahead utilization forecasts for CPU and RAM based on a continuous historical buffer.
* **Default Models:** Random Forest Regressor for CPU; Persistence baseline for RAM.
* **Request Fields (`ForecastRequest`):**
  * `history` *(List[ResourceTelemetryPoint], required)*: Minimum 2 observations (at least 12 recommended, spanning $\ge 300\text{s}$).
    * `timestamp` *(datetime, ISO-8601)*: Observation timestamp.
    * `cpu_utilization_pct` *(float, $\ge 0.0$)*: Measured CPU utilization percentage (multi-core values $> 100.0\%$ permitted).
    * `mem_used_gib` *(float, $\ge 0.0$)*: Memory consumed in Gibibytes (GiB).
  * `ram_strategy` *(string, optional, default `"persistence"`)*: Either `"persistence"` or `"random_forest"`.
  * `node_id` *(string, optional)*: Informational node tag (does not affect calculation).
* **Validation & Constraints:**
  * History must span at least 300 seconds ($\Delta t_{\text{total}} \ge 300$).
  * Sampling cadence must be between 5s and 300s.
  * Trailing observation must not be older than 300 seconds relative to request time.
* **HTTP Status Codes:**
  * `200 OK`: Successful forecast.
  * `400 Bad Request`: History duration $< 300\text{s}$, irregular cadence, stale trailing data, or requesting experimental `"random_forest"` RAM strategy when disabled.
  * `422 Unprocessable Entity`: Negative memory, invalid timestamps, or non-finite values.
  * `503 Service Unavailable`: Forecasting model artifact uninitialized.

#### Request Example
```json
{
  "history": [
    {"timestamp": "2026-11-13T10:00:00Z", "cpu_utilization_pct": 45.2, "mem_used_gib": 16.4},
    {"timestamp": "2026-11-13T10:00:30Z", "cpu_utilization_pct": 48.0, "mem_used_gib": 16.5},
    {"timestamp": "2026-11-13T10:01:00Z", "cpu_utilization_pct": 46.1, "mem_used_gib": 16.4},
    {"timestamp": "2026-11-13T10:01:30Z", "cpu_utilization_pct": 49.3, "mem_used_gib": 16.6},
    {"timestamp": "2026-11-13T10:02:00Z", "cpu_utilization_pct": 52.0, "mem_used_gib": 16.7},
    {"timestamp": "2026-11-13T10:02:30Z", "cpu_utilization_pct": 50.4, "mem_used_gib": 16.5},
    {"timestamp": "2026-11-13T10:03:00Z", "cpu_utilization_pct": 55.1, "mem_used_gib": 16.8},
    {"timestamp": "2026-11-13T10:03:30Z", "cpu_utilization_pct": 53.8, "mem_used_gib": 16.7},
    {"timestamp": "2026-11-13T10:04:00Z", "cpu_utilization_pct": 56.2, "mem_used_gib": 16.9},
    {"timestamp": "2026-11-13T10:04:30Z", "cpu_utilization_pct": 54.0, "mem_used_gib": 16.8},
    {"timestamp": "2026-11-13T10:05:00Z", "cpu_utilization_pct": 58.5, "mem_used_gib": 17.0}
  ],
  "ram_strategy": "persistence"
}
```

#### Response Example
```json
{
  "forecast_generated_from_timestamp": "2026-11-13T10:05:00Z",
  "forecast_target_timestamp": "2026-11-13T10:20:00Z",
  "horizon_minutes": 15,
  "horizon_steps": 30,
  "sampling_interval_sec": 30.0,
  "latest_measured_cpu_pct": 58.5,
  "latest_measured_ram_gib": 17.0,
  "predicted_cpu_utilization_pct": 61.34,
  "predicted_ram_used_gib": 17.0,
  "cpu_delta_pct": 2.84,
  "ram_delta_gib": 0.0,
  "cpu_model_version": "rf-cpu-v1.0.0",
  "ram_model_version": "persistence-baseline-v1.0.0"
}
```

---

### Endpoint 3: Anomaly Detection
* **Route:** `POST /api/ml/detect-anomaly`
* **Purpose:** Evaluates single or batch node telemetry observations to detect anomalous operating states.
* **Default Model:** Global Isolation Forest pipeline (`RobustScaler` + `IsolationForest`).
* **Request Fields (`AnomalyDetectRequest`):**
  * `observations` *(List[AnomalyTelemetryPoint], required)*: $\ge 1$ point.
    * `timestamp` *(datetime, ISO-8601)*: Observation timestamp.
    * `node_id` *(string, required)*: Non-blank node identifier.
    * `cpu_utilization_pct` *(float, $0.0 \le \text{cpu} \le 100.0$)*: Node CPU utilization in percent. **Note: Values $> 100\%$ are rejected here (AIClusterKPI schema).**
    * `mem_available_gb` *(float, $\ge 0.0$)*: **Available memory in Gigabytes (GB)**. *(See Section 5).*
    * `disk_io_wait` *(float, $\ge 0.0$)*: Disk I/O wait index.
    * `net_in_mbps` *(float, $\ge 0.0$)*: Inbound network rate in Megabytes/sec (MB/s).
  * `mode` *(string, optional, default `"global"`)*: Either `"global"` or `"node_specific_experimental"`.
* **HTTP Status Codes:**
  * `200 OK`: Successful anomaly evaluation.
  * `400 Bad Request`: Requesting `"node_specific_experimental"` when disabled.
  * `422 Unprocessable Entity`: Blank `node_id`, `cpu_utilization_pct > 100.0`, or negative metrics.
  * `503 Service Unavailable`: Anomaly detection artifact uninitialized.

#### Request Example
```json
{
  "observations": [
    {
      "timestamp": "2026-11-13T10:05:00Z",
      "node_id": "worker-node-04",
      "cpu_utilization_pct": 94.5,
      "mem_available_gb": 1.2,
      "disk_io_wait": 18.4,
      "net_in_mbps": 125.8
    }
  ],
  "mode": "global"
}
```

#### Response Example
```json
{
  "model_mode": "global",
  "count": 1,
  "predictions": [
    {
      "timestamp": "2026-11-13T10:05:00Z",
      "node_id": "worker-node-04",
      "anomaly_flag": 1,
      "anomaly_score": 0.1842,
      "raw_score_samples": -0.6842,
      "severity": "high",
      "supporting_kpis": {
        "cpu_utilization_pct": 94.5,
        "mem_available_gb": 1.2,
        "disk_io_wait": 18.4,
        "net_in_mbps": 125.8
      },
      "model_version": "isolation-forest-global-v1.0.0"
    }
  ]
}
```
* **Anomaly Flag:** `1` indicates anomaly; `0` indicates normal behavior.
* **Anomaly Score:** Centered score (`-decision_function`). Positive values $(> 0.0)$ indicate anomalous states.
* **Severity Levels:** `normal`, `low`, `medium`, `high`, `critical`.

---

### Endpoint 4: Workload Classification
* **Route:** `POST /api/ml/classify`
* **Purpose:** Maps continuous CPU, RAM, and network telemetry into unsupervised workload behavior clusters.
* **Default Model:** K-Means ($k=3$) with `StandardScaler`.
* **Request Fields (`WorkloadClassifyRequest`):**
  * `history` *(List[ResourceTelemetryPoint], required)*: Continuous observation points spanning $\ge 300\text{s}$ (at least 10 observations).
    * `timestamp` *(datetime, ISO-8601)*
    * `cpu_utilization_pct` *(float, $\ge 0.0$, multi-core permitted)*
    * `mem_used_gib` *(float, $\ge 0.0$, memory used in GiB)*
  * `return_history` *(bool, optional, default `false`)*:
    * `false`: Returns cluster assignment for the single latest telemetry window.
    * `true`: Returns cluster assignments for all usable post-warmup timestamps (omits the first 300s warmup period).
* **HTTP Status Codes:**
  * `200 OK`: Successful classification.
  * `400 Bad Request`: History span $< 300\text{s}$ or observation count $< 10$.
  * `422 Unprocessable Entity`: Negative utilization, non-finite values, or malformed timestamps.
  * `503 Service Unavailable`: KMeans or Scaler artifact uninitialized.

#### Request Example
```json
{
  "history": [
    {"timestamp": "2026-11-13T10:00:00Z", "cpu_utilization_pct": 12.0, "mem_used_gib": 4.1},
    {"timestamp": "2026-11-13T10:00:30Z", "cpu_utilization_pct": 14.5, "mem_used_gib": 4.1},
    {"timestamp": "2026-11-13T10:01:00Z", "cpu_utilization_pct": 11.8, "mem_used_gib": 4.2},
    {"timestamp": "2026-11-13T10:01:30Z", "cpu_utilization_pct": 13.0, "mem_used_gib": 4.1},
    {"timestamp": "2026-11-13T10:02:00Z", "cpu_utilization_pct": 15.2, "mem_used_gib": 4.2},
    {"timestamp": "2026-11-13T10:02:30Z", "cpu_utilization_pct": 12.4, "mem_used_gib": 4.1},
    {"timestamp": "2026-11-13T10:03:00Z", "cpu_utilization_pct": 14.0, "mem_used_gib": 4.3},
    {"timestamp": "2026-11-13T10:03:30Z", "cpu_utilization_pct": 13.1, "mem_used_gib": 4.2},
    {"timestamp": "2026-11-13T10:04:00Z", "cpu_utilization_pct": 12.8, "mem_used_gib": 4.2},
    {"timestamp": "2026-11-13T10:04:30Z", "cpu_utilization_pct": 14.2, "mem_used_gib": 4.1},
    {"timestamp": "2026-11-13T10:05:00Z", "cpu_utilization_pct": 13.5, "mem_used_gib": 4.2}
  ],
  "return_history": false
}
```

#### Response Example
```json
{
  "input_observations": 11,
  "count": 1,
  "predictions": [
    {
      "timestamp": "2026-11-13T10:05:00Z",
      "assignment_type": "unsupervised_kmeans_cluster",
      "cluster_id": 0,
      "descriptive_label": "Low CPU / Low RAM (Steady/Idle)",
      "centroid_distance": 0.4215,
      "distance_threshold_p99": 12.42,
      "is_distant_outlier": false,
      "warning": null,
      "measured_cpu_utilization_pct": 13.5,
      "measured_mem_used_gib": 4.2,
      "model_version": "kmeans-v1.0.0"
    }
  ],
  "history_note": null
}
```

---

## 5. Important Telemetry Schema Differences

> [!WARNING]
> **CRITICAL TELEMETRY MAPPING REQUIREMENT**
> The three ML models were trained on different benchmark datasets with distinct memory semantics. Backend integration engineers **must map memory fields appropriately** for each endpoint.

### The Two Different Memory Concepts
1. **Anomaly Detection (`/api/ml/detect-anomaly`)** expects:
   * **Field:** `mem_available_gb`
   * **Semantic:** **Available / Free Memory** remaining on the node.
   * **Units:** Gigabytes (GB, decimal: $1\text{ GB} = 10^9\text{ bytes}$).
   * **Why:** AIClusterKPI tracks memory starvation (anomalies occur when available memory approaches zero).
2. **Forecasting (`/api/ml/predict`) and Classification (`/api/ml/classify`)** expect:
   * **Field:** `mem_used_gib`
   * **Semantic:** **Used / Consumed Memory** by the active workloads.
   * **Units:** Gibibytes (GiB, binary: $1\text{ GiB} = 2^{30}\text{ bytes} = 1.07374\text{ GB}$).
   * **Why:** CODEF tracks container and pod allocations growing upward.

### Guidance for Backend Integration Engineers
* **Do NOT pass `mem_used_gib` directly into `mem_available_gb`.** Doing so will invert the anomaly detector's logic (causing normal low-memory nodes to appear starved and highly anomalous).
* **Recommended Adapter Logic (Backend side):**
  If your monitoring collector reports Total Memory (`mem_total`) and Used Memory (`mem_used`) in compatible GB units:
  $$\text{mem\_available\_gb} = \max(0.0, \text{mem\_total\_gb} - \text{mem\_used\_gb})$$
  Only perform this calculation if both metrics are available from the same node and share consistent units. If your collector natively supplies `node_memory_MemAvailable_bytes`, convert bytes to GB ($\div 10^9$) and pass directly.

---

## 6. Model Details

### Anomaly Detection (Global Isolation Forest)
* **Model Type:** Scikit-learn `IsolationForest` pipeline wrapped with `RobustScaler`.
* **Input Features (4):** `cpu_utilization_pct`, `mem_available_gb`, `disk_io_wait`, `net_in_mbps`.
* **Preprocessing:** Robust median centering and interquartile range (IQR) scaling.
* **Scoring & Severity:**
  * Raw path length converted to score $s = -\text{score\_samples}(X)$.
  * Severity quantiles from baseline: Normal ($< \text{p95}$), Low ($\ge \text{p95}$), Medium ($\ge \text{p99}$), High ($\ge \text{p99.9}$), Critical (extreme joint deviation).
* **Limitations:** Static threshold boundaries; high false alarm rate on novel, unpatterned network backup spikes.
* **Experimental Node-Specific Detector:** Disabled by default. Can be enabled via `GREENOPS_ENABLE_EXPERIMENTAL_NODE_IF=true`.

### CPU Forecasting (Random Forest Regressor)
* **Model Type:** Scikit-learn `RandomForestRegressor` (`n_estimators=100`, max depth optimized).
* **Forecast Horizon:** Fixed 15 minutes ahead (`target_cpu_15m`).
* **Input Features (36):** Lag values (`lag_1` to `lag_6`), rolling window means, standard deviations, min, max, rate-of-change, and cyclical time encodings ($\sin/\cos$ of hour-of-day and day-of-week).
* **Limitations:** Tree models cannot extrapolate beyond the maximum CPU percentage observed during training; multi-core spikes exceeding the 95th training percentile will saturate at the tree ensemble maximum.

### RAM Forecasting (Persistence Baseline)
* **Strategy:** Baseline Forward Carry: $\hat{y}_{t+15m} = y_t$.
* **Rationale:** In offline evaluation, RAM consumption in cloud telemetry exhibited heavy autocorrelation. A persistence model achieved lower computational overhead and zero risk of tree divergence compared to complex regressors.
* **Experimental RAM Random Forest:** Serialized in `ml/artifacts/forecasting/ram_forecaster.joblib` but **disabled by default**. Keep disabled unless performing offline research.

### Workload Classification (K-Means Clustering)
* **Model Type:** Scikit-learn `KMeans` ($k=3$) with `StandardScaler`.
* **Features (9):** Mean, standard deviation, and peak for CPU, RAM, and network across a 300-second window.
* **Clusters:**
  * **Cluster 0:** *Low CPU / Low RAM (Steady/Idle Service)*.
  * **Cluster 1:** *High CPU / Moderate RAM (Compute-Intensive Variable Service)*.
  * **Cluster 2:** *Moderate CPU / High RAM (Memory-Intensive / Batch Pipeline)*.
* **Outlier Detection:** Points with centroid distance $> 12.42$ (validation p99 threshold) are flagged with `is_distant_outlier = true`.
* **Limitations:** Assumes convex cluster geometry; distribution drift over time may increase outlier rates.

---

## 7. Model Evaluation Summary

These metrics reflect **historical offline benchmark evaluations** conducted during Phases 2, 3, and 4 on test splits. They are documented here for technical transparency and do **not** represent a contract of live production accuracy.

### Global Isolation Forest (Evaluated on AIClusterKPI Test Split)
* **Precision:** `0.1629` (16.29%)
* **Recall:** `0.0539` (5.39%)
* **F1-Score:** `0.0810`
* **False Positive Rate (FPR):** `1.89%`
* **Average Precision:** `0.1149`
* *Interpretation:* Tuned to maintain a very low false positive rate ($< 2\%$) in enterprise clusters, resulting in selective anomaly flagging with lower raw recall.

### Node-Specific Isolation Forest (Experimental Reference)
* **Recall:** `0.2193` (21.93%)
* **False Positive Rate (FPR):** `4.58%`
* *Status:* Remained experimental due to higher false positive rate ($4.58\%$) and increased memory footprint across hundreds of nodes.

### CPU Random Forest Forecaster (Evaluated on CODEF Test Split)
* **Mean Absolute Error (MAE):** `17.2107`
* **Root Mean Squared Error (RMSE):** `25.6653`
* **Coefficient of Determination ($R^2$):** `0.3089`
* **Baseline Comparison:** Outperforms persistence baseline RMSE (`32.1594`) by a 20.2% error reduction.

### Workload K-Means Clustering (Evaluated on CODEF Test Split)
* **Number of Clusters:** `3`
* **Test Silhouette Score:** `0.225`
* **Validation p99 Centroid Distance Cutoff:** `12.42`
* **Test Outlier Rate:** `28.30%` of test points exceeded the validation p99 distance, demonstrating natural workload drift and justifying the presence of the `is_distant_outlier` flag.

---

## 8. Model Artifact Inventory

The ML module requires exactly **seven production artifacts** located in `ml/artifacts/`. All seven are tracked in Git via `ml/.gitignore`:

| # | Artifact Relative Path | Size | Description | Required For Default API |
| :- | :--- | :--- | :--- | :---: |
| 1 | `ml/artifacts/anomaly/isolation_forest_pipeline.joblib` | 365,875 B | Trained Isolation Forest & RobustScaler | **YES** |
| 2 | `ml/artifacts/anomaly/model_metadata.json` | 1,392 B | Feature schemas & severity thresholds | **YES** |
| 3 | `ml/artifacts/forecasting/cpu_forecaster.joblib` | 8,776,733 B | 15m CPU Random Forest Regressor | **YES** |
| 4 | `ml/artifacts/forecasting/forecasting_metadata.json` | 8,066 B | 36-feature ordering & lag definitions | **YES** |
| 5 | `ml/artifacts/workload_classification/kmeans_model.joblib` | 5,944 B | 3-cluster K-Means model | **YES** |
| 6 | `ml/artifacts/workload_classification/scaler.joblib` | 653 B | StandardScaler for 9 window features | **YES** |
| 7 | `ml/artifacts/workload_classification/clustering_metadata.json` | 14,772 B | Centroid profiles & distance cutoffs | **YES** |

> [!IMPORTANT]
> **Artifact Protection**: Never delete, move, or rename these seven files. The ML API requires all seven at startup; if any default file is missing, the service starts in `degraded` mode and returns HTTP 503 on the affected routes.

---

## 9. Experimental Features & Environment Variables

All experimental capabilities are isolated and strictly disabled by default.

### Environment Flags
| Environment Variable | Default | Accepted Values | Behavior When True |
| :--- | :---: | :---: | :--- |
| `GREENOPS_ENABLE_EXPERIMENTAL_NODE_IF` | `false` | `1`, `true`, `yes`, `on` | Enables `mode="node_specific_experimental"` on `/api/ml/detect-anomaly`. |
| `GREENOPS_ENABLE_EXPERIMENTAL_RAM_RF` | `false` | `1`, `true`, `yes`, `on` | Enables `ram_strategy="random_forest"` on `/api/ml/predict`. |

### Path Overrides (Optional)
If running in specialized container environments with external volume mounts, standard paths can be overridden via:
* `GREENOPS_ANOMALY_MODEL_PATH`
* `GREENOPS_CPU_FORECAST_MODEL_PATH`
* `GREENOPS_FORECAST_METADATA_PATH`
* `GREENOPS_KMEANS_MODEL_PATH`
* `GREENOPS_KMEANS_SCALER_PATH`
* `GREENOPS_KMEANS_METADATA_PATH`

---

## 10. Error Handling & Operational Behaviour

### Lifespan Model Loading
* During FastAPI application startup (`@asynccontextmanager lifespan`), the service loads all model binaries into single-process memory.
* **Fail-Safe Startup:** If an artifact is corrupt or missing, the server **does not crash**. It logs a critical error, marks that component as unavailable, and transitions `status` to `degraded`.
* **Zero Runtime Retraining:** Inferences do not touch disk or call `.fit()`. Memory usage remains flat during sustained traffic.

### Standardized HTTP Status Code Summary

| HTTP Code | Exception Trigger | Client Remediation |
| :---: | :--- | :--- |
| **`200 OK`** | Successful execution | Normal operation. |
| **`400 Bad Request`** | History buffer $< 300\text{s}$, irregular cadence, stale trailing observation ($> 300\text{s}$ old), or requesting a disabled experimental mode | Adjust telemetry buffer duration and cadence; remove experimental request flags. |
| **`422 Unprocessable`** | Missing fields, blank `node_id`, `cpu > 100%` on anomaly route, negative numbers, or non-finite values | Validate payload against Pydantic schema before dispatching. |
| **`503 Unavailable`** | Underlying model artifact was not loaded or is missing on disk | Check `/api/ml/status` to determine which artifact is unavailable; ensure all 7 production artifacts exist in `ml/artifacts/`. |
| **`500 Error`** | Unhandled server exception | Stripped of internal filesystem paths and tracebacks; check server logs for details. |

---

## 11. Integration Checklist for the Team Leader

Use this step-by-step checklist when integrating the backend with the ML API:

- [ ] **1. Verify Python & Dependencies:** Confirm Python 3.10–3.13 is active and `pip install -r ml/requirements.txt` succeeds.
- [ ] **2. Verify Production Artifacts:** Confirm all 7 production files are present in `ml/artifacts/` (~8.75 MB total).
- [ ] **3. Launch API on Port 8001:** Start the service with `uvicorn ml.api.main:app --host 127.0.0.1 --port 8001 --workers 1`.
- [ ] **4. Verify Health Endpoint:** Confirm `GET http://127.0.0.1:8001/api/ml/status` returns `"status": "healthy"`.
- [ ] **5. Configure Backend Base URL:** Point backend ML clients to `http://127.0.0.1:8001` (or your Docker container hostname).
- [ ] **6. Map Telemetry Fields Correctly:**
  - Route `/api/ml/detect-anomaly`: Send `mem_available_gb` (Available/Free memory in GB; CPU clamped to $[0, 100]$).
  - Routes `/api/ml/predict` and `/api/ml/classify`: Send `mem_used_gib` (Consumed memory in GiB; CPU $> 100\%$ permitted).
- [ ] **7. Ensure Valid Timestamps:** Send standard ISO-8601 UTC strings (e.g. `2026-11-13T10:00:00Z`).
- [ ] **8. Maintain Minimum Buffer Lengths:** Buffer at least 12 observations spanning $\ge 300$ seconds at consistent cadence (e.g. 15s or 30s) for `/predict` and `/classify`.
- [ ] **9. Implement Error Handling in Backend:** Catch HTTP 400, 422, and 503 responses gracefully and avoid crashing the backend pipeline on transient ML errors.
- [ ] **10. Treat ML Outputs as Advisory:** Use anomaly scores, predictions, and cluster assignments as probabilistic signals to guide optimization rules rather than unconditional hard assertions.

---

## 12. Known Limitations & Recommendations

### Known Limitations
1. **Low Anomaly Recall (Global Isolation Forest):** The detector is tuned for high specificity (FPR $< 2\%$) to prevent alert fatigue in large clusters. It will catch severe spikes and memory exhaustion but may miss subtle, slow-creeping degradations.
2. **CPU Tree Extrapolation Limits:** Random Forest regressors cannot predict beyond the maximum values seen during training. In extreme multi-core cluster overcommit scenarios, predictions will flatten at the training ceiling.
3. **RAM Persistence Inertia:** The default RAM forecast carries current usage forward. It cannot predict sudden, unannounced batch allocations or sudden pod terminations.
4. **Workload Cluster Shift:** The K-Means model was trained on historical traces. Modern production clusters may exhibit novel operational profiles that show up as `is_distant_outlier = true`.

### Recommendations for Future Sprints (Post-Handover)
* **Backend Normalization Layer:** Build a small telemetry adapter in the backend service that automatically translates node exporter metrics (`MemAvailable`, `MemTotal`, `MemFree`) into the specific units expected by each endpoint.
* **Deterministic Docker Lockfile:** For enterprise CI/CD container builds, generate a pinned `requirements.lock` with SHA hashes to ensure reproducible builds across multi-architecture nodes.
* **Dynamic Recalibration:** Schedule monthly offline jobs to recalibrate Isolation Forest severity quantiles on newly collected production baselines.

---

## 13. Ownership & Handover Boundary

To ensure smooth project collaboration, ownership responsibilities are delineated as follows:

| Component / Responsibility | ML Engineer (Aarav Pandey) | Integration Team / Team Leader |
| :--- | :---: | :---: |
| **Model Architectures & Training** | **Owner** | Consumer |
| **Model Evaluation & Metric Reports** | **Owner** | Consumer |
| **Artifact Generation & Integrity** | **Owner** | Consumer |
| **ML Inference Logic (`ml/inference/`)** | **Owner** | Consumer |
| **ML FastAPI Serving Layer (`ml/api/`)** | **Owner** | Consumer |
| **ML API Request/Response Schemas** | **Owner** | Consumer |
| **ML Setup & Integration Documentation** | **Owner** | Consumer |
| **Backend Telemetry Ingestion & Forwarding** | Out of Scope | **Owner** |
| **Frontend Dashboard & Visualizations** | Out of Scope | **Owner** |
| **Prometheus / Exporter Monitoring Setup** | Out of Scope | **Owner** |
| **Carbon-Aware Optimization & Schedulers** | Out of Scope | **Owner** |
| **End-to-End Orchestration & Deployment** | Out of Scope | **Owner** |

---
*End of Handover Documentation. For technical inquiries regarding ML schemas or inference behavior, consult `ml/schemas/api.py` and `ml/api/dependencies.py`.*

