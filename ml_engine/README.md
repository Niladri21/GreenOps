# GreenOps Machine Learning Intelligence Engine

Production-grade Machine Learning Engine for GreenOps: Intelligent Infrastructure Monitoring, Resource Forecasting, Hardware-Calibrated Energy Prediction, Multi-Metric Anomaly Detection, and Actionable Optimization Recommendations.

---

## 1. Architecture Overview

The `ml_engine` package is a high-performance, modular ML system that seamlessly consumes ML-ready telemetry datasets produced by the GreenOps Telemetry Pipeline (`telemetry_pipeline`) or streaming telemetry dictionaries from the Monitoring Agent (`monitoring`).

```
                              ┌─────────────────────────────────────────┐
                              │  Telemetry Pipeline / Monitoring Agent   │
                              └────────────────────┬────────────────────┘
                                                   │
                                                   ▼
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│                                    GreenOps ML Engine Gateway                                 │
│                                      (GreenOpsMLEngine)                                       │
├──────────────────────┬──────────────────────┬───────────────────┬─────────────────────────────┤
│ 1. Forecasting       │ 2. Energy Engine     │ 3. Anomaly Engine │ 4. Optimization Engine      │
│                      │                      │                   │                             │
│ • CPUPredictor       │ • EnergyEstimator    │ • RollingZScore   │ • RecommendationEngine      │
│ • MemoryPredictor    │ • EnergyForecaster   │ • IsolationForest │ • Advisory Mode Enforcement │
│ • DiskPredictor      │ • Sensor vs Model    │ • Metric Attribution│ • Multi-Resource Rightsizing│
│ • NetworkPredictor   │ • kWh Calculation    │ • Severity Scoring│ • Power & Carbon Impact     │
│ • Ridge & Baseline   │ • Hardware Profiles  │ • Evidence Audit  │ • Explicit Authorization Req│
└──────────────────────┴──────────────────────┴───────────────────┴─────────────────────────────┘
                                                   │
                                                   ▼
                              ┌─────────────────────────────────────────┐
                              │       Unified InferenceOutput JSON       │
                              │  (Forecasts + kWh + Anomalies + Recs)   │
                              └─────────────────────────────────────────┘
```

---

## 2. Directory Structure

```
ml_engine/
├── config/
│   ├── __init__.py
│   └── ml_config.py                    # Pydantic v2 schemas for all ML subsystems
├── forecasting/
│   ├── __init__.py
│   ├── base.py                         # BaseForecaster, RidgeRegression, PersistenceForecaster
│   ├── cpu_predictor.py                # CPU % trend, peak projection, high-pressure risk
│   ├── memory_predictor.py             # RAM % trend, hours-to-exhaustion calculation
│   ├── disk_predictor.py               # Storage capacity trend, days-to-critical projection
│   └── network_predictor.py            # Inbound/outbound throughput & bandwidth velocity
├── energy/
│   ├── __init__.py
│   ├── energy_estimator.py             # Hardware power models & direct sensor/RAPL derivation
│   └── energy_forecaster.py            # Future energy (kWh) projection & power horizons
├── anomaly_detection/
│   ├── __init__.py
│   ├── anomaly_detector.py             # Rolling Z-score & Isolation Forest ensemble
│   └── anomaly_scoring.py              # AnomalyRecord, metric attribution & severity classification
├── optimization/
│   ├── __init__.py
│   └── recommendation_engine.py        # Explainable optimization recommendations (advisory only)
├── training/
│   ├── __init__.py
│   ├── evaluator.py                    # Chronological split, MAE/MSE/RMSE/R² & Precision/Recall/F1
│   └── trainer.py                      # Training pipeline, baseline comparison, model promotion
├── model_management/
│   ├── __init__.py
│   └── model_registry.py               # ModelRegistry, metadata tracking, serialization
├── inference/
│   ├── __init__.py
│   └── inference_engine.py             # GreenOpsMLEngine unified gateway
├── tests/
│   ├── __init__.py
│   ├── test_forecasting.py
│   ├── test_energy.py
│   ├── test_anomaly_detection.py
│   ├── test_optimization.py
│   ├── test_model_management_and_training.py
│   └── test_inference_pipeline.py
├── __init__.py
└── README.md
```

---

## 3. Core Modules & Methodology

### A. Resource Forecasting (`ml_engine.forecasting`)
- **Mathematical Solver**: High-performance $L_2$-regularized closed-form Ridge Regression ($w = (X^T X + \alpha I)^{-1} X^T y$) implemented with pure NumPy for zero-dependency resilience and deterministic speed, complemented by a Persistence baseline forecaster.
- **CPU Predictor**: Calculates velocity slope ($d\%/dt$), peak projected utilization, and flags saturation risks when load exceeds 85%.
- **Memory Predictor**: Analyzes consumption velocity and estimates `hours_to_exhaustion` based on available headroom.
- **Disk Predictor**: Forecasts storage capacity and projects `days_to_critical` before crossing the 90% threshold.
- **Network Predictor**: Models concurrent inbound (`rx`) and outbound (`tx`) bandwidth trajectories.

### B. Energy Prediction (`ml_engine.energy`)
- **Direct Sensor vs Estimation**: Strictly tracks measurement source and confidence:
  - **Measured**: Direct PSU / IPMI telemetry or RAPL energy microjoule delta ($\text{Watts} = \frac{\Delta \text{energy\_uj}}{\Delta t \times 10^6}$). Confidence = 0.98–1.0.
  - **Estimated**: Empirical hardware profile combining dynamic non-linear CPU power, memory wattage, disk active draw, and PUE:
    $$P_{\text{server}} = P_{\text{idle}} + (P_{\text{tdp}} - P_{\text{idle}}) \left(0.8 \frac{U_{\text{cpu}}}{100} + 0.2 \left(\frac{U_{\text{cpu}}}{100}\right)^2\right) + P_{\text{ram}} + P_{\text{disk}}$$
    $$P_{\text{facility}} = P_{\text{server}} \times \text{PUE}$$
- **Energy Demand Formula**:
  $$\text{Energy (kWh)} = \frac{\overline{P}_{\text{Watts}} \times \Delta t_{\text{hours}}}{1000}$$

### C. Anomaly Detection (`ml_engine.anomaly_detection`)
- **Dual-Engine Architecture**:
  1. **Rolling Z-Score Detector**: Uses rolling mean $\mu$ and standard deviation $\sigma$ to dynamically identify spikes exceeding $3.0\sigma$.
  2. **Isolation Forest Ensemble**: Space-partitioning random tree ensemble calculating average path lengths $\mathbb{E}(h(x))$ and anomaly score $s(x, n) = 2^{-\frac{\mathbb{E}(h(x))}{c(n)}}$.
- **Metric Attribution**: Identifies precisely which metric caused the anomaly, calculates normalized scores (0.0 to 1.0), and categorizes into `NORMAL`, `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`.

### D. Intelligent Optimization (`ml_engine.optimization`)
- **Strict Advisory Mode**: All recommendations set `requires_authorization = True`. The engine **never** terminates processes or modifies system settings without explicit human authorization.
- **Explainable Recommendations**: Each recommendation details:
  - `recommendation_id`, `resource_id`, `category` (CPU, Memory, Disk, Network, Energy).
  - `problem_detected`, `supporting_telemetry` snapshot, `suggested_action`, and `expected_benefit`.
  - `confidence_score` and `priority` (`low`, `medium`, `high`, `critical`).

---

## 4. Usage Example

```python
import pandas as pd
from ml_engine import GreenOpsMLEngine

# 1. Initialize ML Engine
engine = GreenOpsMLEngine()

# 2. Provide telemetry DataFrame, dict, or Prompt 3 PreparedMLDataset
telemetry_data = pd.DataFrame({
    "cpu_percent": [25.0, 28.0, 31.0, 35.0, 38.0],
    "memory_percent": [52.0, 52.5, 53.0, 53.5, 54.0],
    "disk_percent": [72.0, 72.1, 72.2, 72.3, 72.4],
    "network_rx_bytes_sec": [12000.0, 14000.0, 16000.0, 18000.0, 20000.0],
    "network_tx_bytes_sec": [8000.0, 8500.0, 9000.0, 9500.0, 10000.0],
})

# 3. Run full-pipeline inference
output = engine.predict(telemetry_data, resource_id="host-cluster-01", horizon=12)

print(f"System Status: {output.system_status} (Inference Latency: {output.latency_ms:.2f} ms)")
print(f"Projected Energy: {output.energy_forecast['projected_energy_kwh']} kWh")
print(f"Active Anomalies: {len(output.anomalies)}")
print(f"Actionable Recommendations: {len(output.recommendations)}")
```

---

## 5. Model Management & Lifecycle

- **Registry**: Saved in `.ml_models/` with JSON metadata (feature definitions, hyperparameters, evaluation metrics, timestamps, sample counts) and atomic joblib/pickle model serialization.
- **Evaluation**: Chronological train/test split prevents lookahead data leakage in time-series evaluation. Models are only promoted if candidate validation metrics beat the persistence baseline.
