# GreenOps — Machine Learning Module

## Overview
The ML module analyzes infrastructure telemetry to identify unusual resource behavior, predict future resource utilization, and classify workload patterns.

Its purpose is to provide intelligent insights that help GreenOps identify potential inefficiencies and support better optimization decisions.

**Assigned Member:** Member 4 — Machine Learning Developer

## Technology Stack
- Python
- Pandas
- NumPy
- Scikit-learn
- Statsmodels or suitable forecasting libraries
- Joblib
- Matplotlib (for development and evaluation)

## Folder Structure
```text
ml/
├── preprocessing/
│   ├── data_cleaning.py
│   ├── feature_engineering.py
│   └── telemetry_loader.py
├── prediction/
│   ├── cpu_forecasting.py
│   └── memory_forecasting.py
├── anomaly_detection/
│   ├── detector.py
│   └── anomaly_scoring.py
├── workload_analysis/
│   └── classifier.py
├── inference/
│   ├── pipeline.py
│   └── predictor.py
├── models/
├── schemas/
│   └── ml_output.py
├── tests/
├── requirements.txt
└── README.md
```

## Core Responsibilities

1. **Data Preprocessing:** Clean and prepare telemetry received from the Backend.
2. **CPU Forecasting:** Predict future CPU utilization.
3. **Memory Forecasting:** Predict future memory utilization.
4. **Anomaly Detection:** Identify unusual infrastructure behavior.
5. **Workload Classification:** Identify workload patterns and utilization characteristics.
6. **Inference Pipeline:** Provide structured ML outputs for the Backend.
7. **Model Evaluation:** Evaluate accuracy, reliability, and performance.

## ML Workflow

```text
Backend Telemetry
       |
       v
Data Preprocessing
       |
       v
Feature Engineering
       |
       +------------------+
       |                  |
       v                  v
CPU/Memory Forecast   Anomaly Detection
       |                  |
       v                  v
Workload Classification
       |
       v
ML Inference Pipeline
       |
       v
Structured ML Output
       |
       v
GreenOps Backend
```

## Expected Output

The ML module should return structured results containing:

- Resource ID
- Prediction timestamp
- Model version
- CPU forecast
- Memory forecast
- Forecast horizon
- Anomaly detection result
- Anomaly score
- Workload classification
- Confidence score, where supported

Unsupported predictions should be represented as null rather than fabricated values.

## Setup

```bash
cd ml
python -m venv venv
```

Activate the environment and install dependencies:

```bash
pip install -r requirements.txt
```

Run tests:

```bash
python -m pytest tests/
```

## Development Guidelines
- Begin with synthetic telemetry while real data collection is being integrated.
- Avoid training on incomplete or invalid data without validation.
- Maintain consistent metric units and timestamps.
- Evaluate models against appropriate baselines.
- Record model versions and training assumptions.
- Do not treat every anomaly as proof of wasted resources.
- Return structured outputs compatible with Backend schemas.

## Integration Dependencies
- Monitoring: provides infrastructure telemetry through the Backend.
- Backend: provides validated data and receives ML results.
- Optimization: uses ML insights as supporting evidence for recommendations.
- Frontend: displays predictions and anomaly insights.

## Expected Outcome
An ML intelligence layer that transforms infrastructure telemetry into useful forecasts, anomaly alerts, and workload insights.
