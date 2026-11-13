# GreenOps Machine Learning

This directory contains the machine learning models responsible for resource utilization prediction, anomaly detection, and workload classification.

- **Responsible Member**: Aarav Pandey
- **Technology**: Python, Scikit-learn, Pandas, NumPy, Matplotlib, Joblib, PyTorch, XGBoost, FastAPI, Pydantic

---

## 1. Module Overview & Architecture

The **GreenOps ML Module** provides intelligence for carbon-aware cloud resource optimization. By modeling cloud resource utilization, identifying anomalies, and classifying workload types, the ML subsystem powers intelligent decision-making across the GreenOps platform (integrating with monitoring, backend, and optimization engines).

### Core Pillars
1. **Resource Utilization Forecasting** (`models/forecasting/`): Predicts near-term and medium-term CPU, memory, and energy demands to enable proactive carbon-aware autoscaling and power management.
2. **Anomaly Detection** (`models/anomaly_detection/`): Identifies uncharacteristic workload spikes, memory leaks, and inefficient resource consumption patterns before they cause carbon and energy wastage.
3. **Workload Classification** (`models/workload_classification/`): Classifies cloud workloads (batch jobs, streaming, latency-sensitive microservices, background tasks) to apply tailored green optimization strategies.

---

## 2. Directory Structure & Component Roles

```
ml/
├── README.md                      # ML module documentation & architectural guide
├── requirements.txt               # Python package dependencies for ML module
├── __init__.py                    # ML package entry point
│
├── data/                          # Data management subsystem
│   ├── README.md                  # Dataset placement guide & format specifications
│   ├── __init__.py
│   ├── raw/                       # Unprocessed benchmark datasets (git-ignored)
│   │   ├── SMD/                   # Server Machine Dataset files
│   │   ├── NAB/                   # Numenta Anomaly Benchmark files
│   │   └── Alibaba/               # Alibaba Cluster Trace data
│   ├── processed/                 # Cleaned, normalized, and feature-ready datasets
│   ├── synthetic/                 # Synthetically generated traces for testing
│   └── adapters/                  # Ingestion loaders mapping raw benchmarks to GreenOps schema
│
├── features/                      # Feature engineering & transformation logic
│   └── __init__.py                # Windowing, lag features, rolling statistics, encodings
│
├── schemas/                       # Pydantic data schemas & validation models
│   └── __init__.py                # Telemetry schemas, prediction inputs/outputs, contract models
│
├── models/                        # Model definitions & architectures
│   ├── __init__.py
│   ├── anomaly_detection/         # Isolation Forest, Autoencoders, LOF models
│   ├── forecasting/               # Time-series forecasters (ARIMA, XGBoost, LSTM/GRU)
│   └── workload_classification/   # Random Forest, Gradient Boosted Classifiers
│
├── training/                      # Training workflows & automation
│   ├── README.md
│   ├── __init__.py
│   └── pipelines/                 # End-to-end training, hyperparameter tuning & cross-validation
│
├── artifacts/                     # Serialized model weights & pipeline binaries (git-ignored)
│   ├── anomaly/                   # Saved anomaly detection checkpoints & scalers
│   ├── forecasting/               # Saved forecasting weights & state dicts
│   └── classification/            # Saved workload classifier models & label encoders
│
├── evaluation/                    # Model evaluation & benchmarking
│   ├── README.md
│   ├── __init__.py
│   ├── metrics/                   # Custom loss functions, accuracy, MAE/RMSE, F1-score utilities
│   ├── plots/                     # Generated visual plots, confusion matrices, ROC curves
│   └── reports/                   # Performance benchmarks and markdown/JSON validation reports
│
├── inference/                     # Low-latency inference engines
│   └── __init__.py                # Model loaders, batch/real-time inference runners
│
├── api/                           # Model serving API layer
│   ├── __init__.py
│   └── routes/                    # FastAPI endpoints exposing inference services to Backend
│
├── notebooks/                     # Exploratory Data Analysis & Prototyping
│   └── README.md                  # Jupyter notebooks for experiments and visualizations
│
├── scripts/                       # Automation and utility scripts
│   └── __init__.py                # CLI runners for data prep, training trigger, and evaluation
│
├── config/                        # Configuration parameters
│   └── __init__.py                # YAML / Python settings (hyperparameters, paths, feature lists)
│
└── tests/                         # Unit and integration test suite
    └── __init__.py                # Pytest cases verifying data adapters, features, and models
```

---

## 3. Dataset Placement Guide

Benchmark datasets are intentionally not stored in Git. Please download the datasets and place them manually into their respective directories:

### 1. Server Machine Dataset (SMD)
- **Target Folder**: `ml/data/raw/SMD/`
- **Description**: Collected over 5 weeks from 28 machines across 3 server groups by a large Internet firm.
- **Expected Files**:
  - `machine-1-1.txt`, `machine-1-2.txt`, etc.
  - Or subdirectories: `train/`, `test/`, `test_label/`, and `interpretation_label/`
- **Usage**: Multi-variate anomaly detection and metric correlation modeling.

### 2. Numenta Anomaly Benchmark (NAB)
- **Target Folder**: `ml/data/raw/NAB/`
- **Description**: Real-world cloud metrics with timestamps and labeled anomaly windows.
- **Expected Files**:
  - `realAWSCloudwatch/` (e.g., `ec2_cpu_utilization_*.csv`, `rds_cpu_utilization_*.csv`)
  - `labels/raw/combined_labels.json`
- **Usage**: Validating streaming anomaly detectors on cloud server infrastructure.

### 3. Alibaba Cluster Trace Data
- **Target Folder**: `ml/data/raw/Alibaba/`
- **Description**: Large-scale cluster telemetry containing co-located batch and microservice container traces.
- **Expected Files**:
  - CSV / compressed files such as `container_usage.csv`, `batch_task.csv`, `machine_usage.csv`
- **Usage**: Workload classification, diurnal utilization profiling, and cluster resource forecasting.

---

## 4. Setup & Installation

To set up the development environment for the Machine Learning module:

```bash
# 1. Navigate to the ML directory
cd ml

# 2. Create and activate a Python virtual environment (Python 3.10+ recommended)
python -m venv .venv

# Windows PowerShell:
.venv\Scripts\Activate.ps1

# Linux / macOS:
source .venv/bin/activate

# 3. Install required dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 5. Team Safety & Version Control Guidelines
- **Zero Impact on Teammates**: All ML code, models, and artifacts reside strictly in `ml/`. Teammates working on `backend/`, `frontend/`, `monitoring/`, or `optimization/` can develop independently.
- **Git Ignore Safeguards**: Raw dataset files in `ml/data/raw/`, serialized model checkpoints in `ml/artifacts/`, and bulky evaluation dumps in `ml/evaluation/` are git-ignored. Keep directory structures intact with `.gitkeep`.
- **Contracts**: Data models and inference endpoints exposed in `ml/schemas/` and `ml/api/` will adhere strictly to team API contracts.
