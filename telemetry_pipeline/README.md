# GreenOps — Telemetry Pipeline Normalization & ML Data Preprocessing Module

A production-grade telemetry pipeline and machine learning preprocessing engine for the **GreenOps Intelligent Infrastructure Monitoring & Optimization Platform**.

This module ingests raw telemetry from the On-Premises Monitoring Agent, Prometheus targets, and AWS CloudWatch, rectifying defects, validating schemas, imputing missing values without data leakage, detecting statistical outliers, generating time-series features, and producing standardized, scaled datasets for downstream ML forecasting and anomaly detection models.

---

## 1. Pipeline Architecture

```text
       [On-Premises Monitoring Agent] (Section 6 JSON, CommonTelemetry, CSV)
                                |
                                v
               ┌─────────────────────────────────┐
               │  A. Telemetry Ingestion Layer   │  telemetry_pipeline.ingestion
               │  - Batch & single-item parsing  │
               │  - Quarantine invalid items     │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ B. Telemetry Normalization      │  telemetry_pipeline.normalization
               │ - Standard metric names         │
               │ - Standard units (bytes, bps, %)│
               │ - UTC ISO-8601 timestamps       │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ C. Data Quality & Validation    │  telemetry_pipeline.validation
               │ - Pydantic range checks [0,100] │
               │ - Deduplication per resource    │
               │ - DataQualityReport generation  │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ D & E. Preprocessing Engine     │  telemetry_pipeline.preprocessing
               │ - Missing values: bounded ffill │
               │ - Outliers: IQR, Z-score, roll  │
               │ - Scalers: Standard, MinMax     │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ F. Time-Series Aggregation      │  telemetry_pipeline.timeseries
               │ - Rate-safe window aggregations │
               │ - Uniform time-grid resampling  │
               │ - Cadence gap detection         │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ G. Feature Engineering for ML   │  telemetry_pipeline.feature_engineering
               │ - Past-only rolling statistics  │
               │ - Backward lag shifts (t-1, t-2)│
               │ - Trends & temporal features    │
               └────────────────┬────────────────┘
                                │
                                v
               ┌─────────────────────────────────┐
               │ H. ML Dataset Preparation       │  telemetry_pipeline.dataset
               │ - Chronological splitting       │
               │ - Train-only scaler fitting     │
               │ - Separate features from meta   │
               └────────────────┬────────────────┘
                                │
                                v
             [Structured ML-Ready Datasets (X, y)]
                (Ready for Member 4's Models)
```

---

## 2. Directory Structure

```text
telemetry_pipeline/
│
├── __init__.py                     # Package entry point and public exports
├── config/
│   ├── __init__.py
│   └── pipeline_config.py          # Pydantic v2 configuration schemas & thresholds
├── ingestion/
│   ├── __init__.py
│   └── telemetry_ingestion.py      # Multi-format ingestion with quarantine isolation
├── normalization/
│   ├── __init__.py
│   └── normalizer.py               # Canonical metric naming, standard units, UTC normalization
├── validation/
│   ├── __init__.py
│   ├── schema_validator.py         # Strict Pydantic v2 record schema validation
│   └── data_quality.py             # Data quality audits, null rate scoring, deduplication
├── preprocessing/
│   ├── __init__.py
│   ├── missing_values.py           # Leak-free bounded imputation (ffill, bfill, median, mask)
│   ├── outlier_detection.py        # Non-destructive statistical outlier detection (IQR, Z-score)
│   └── scaling.py                  # StandardScaler, MinMaxScaler, RobustScaler implementations
├── timeseries/
│   ├── __init__.py
│   ├── aggregation.py              # Rate-safe window aggregation (mean, min, max, std)
│   └── resampling.py               # Time-grid resampling and sampling cadence gap analysis
├── feature_engineering/
│   ├── __init__.py
│   └── feature_extractor.py        # Past-facing rolling stats, lags, trends, temporal features
├── dataset/
│   ├── __init__.py
│   ├── dataset_builder.py          # Feature matrix assembly, scaler fitting, metadata separation
│   └── dataset_splitter.py         # Strict chronological train/val/test partitioning
├── pipeline.py                     # Master TelemetryPipeline orchestrator
├── tests/                          # 28-test automated Pytest verification suite
└── README.md                       # Comprehensive architectural documentation
```

---

## 3. Supported Metrics & Canonical Units

| Metric Name | Canonical Unit | Value Constraints | Description |
| :--- | :--- | :--- | :--- |
| `cpu_utilization_percent` | percent | $0.0 \le x \le 100.0$ | Overall CPU consumption percentage |
| `cpu_physical_cores` | integer | $\ge 1$ | Physical CPU core count |
| `cpu_logical_cores` | integer | $\ge 1$ | Logical thread count |
| `cpu_frequency_mhz` | megahertz | $\ge 0.0$ | Current operating frequency |
| `memory_total_bytes` | bytes | $\ge 0$ | Total installed physical RAM |
| `memory_used_bytes` | bytes | $\ge 0$ | Currently occupied physical RAM |
| `memory_available_bytes` | bytes | $\ge 0$ | RAM available for allocations |
| `memory_utilization_percent`| percent | $0.0 \le x \le 100.0$ | RAM utilization percentage |
| `swap_total_bytes` | bytes | $\ge 0$ | Total configured swap space |
| `swap_used_bytes` | bytes | $\ge 0$ | Occupied swap space |
| `swap_utilization_percent` | percent | $0.0 \le x \le 100.0$ | Swap utilization percentage |
| `disk_total_bytes` | bytes | $\ge 0$ | Total disk capacity |
| `disk_used_bytes` | bytes | $\ge 0$ | Occupied disk capacity |
| `disk_free_bytes` | bytes | $\ge 0$ | Free disk capacity |
| `disk_utilization_percent` | percent | $0.0 \le x \le 100.0$ | Primary disk utilization percentage |
| `disk_read_bytes_per_sec` | bytes/sec | $\ge 0.0$ | Disk read I/O throughput |
| `disk_write_bytes_per_sec`| bytes/sec | $\ge 0.0$ | Disk write I/O throughput |
| `network_download_bytes_per_sec`| bytes/sec | $\ge 0.0$ | Inbound network throughput |
| `network_upload_bytes_per_sec` | bytes/sec | $\ge 0.0$ | Outbound network throughput |
| `system_uptime_seconds` | seconds | $\ge 0.0$ | System uptime duration |

---

## 4. Key Architectural Guarantees

### 4.1 Data Leakage Prevention
- **Strictly Past-Facing Rolling Statistics**: All rolling windows enforce `center=False` and `min_periods=1`, ensuring observation $t$ only incorporates observations $\le t$.
- **Positive-Only Lags**: Lags use strictly positive backward shifts ($t-1, t-2$).
- **Per-Resource Isolation**: All time-series groupings are partitioned strictly by `resource_id`.
- **Train-Only Scaler Fitting**: Scalers (`StandardScaler`, `MinMaxScaler`, `RobustScaler`) are fitted strictly on the chronologically oldest training split (`train_df`). The fitted scaler is then frozen and applied to validation, test, and inference data.

### 4.2 Rate-Safe Aggregation
- Percentages and throughput rates are aggregated using **mean**, **min**, **max**, **median**, or **std**.
- Summing percentages or rates is mathematically invalid and strictly prohibited by the pipeline.

### 4.3 Non-Destructive Outlier Handling
- Outlier detection (IQR, Z-score, rolling statistical bounds) annotates rows with boolean indicators (`*_is_outlier`) and diagnostic counters (`outlier_count_total`).
- Real physical hardware spikes are preserved for downstream ML anomaly detection rather than erased.

---

## 5. Usage Examples

### 5.1 End-to-End Batch Processing
```python
from telemetry_pipeline import TelemetryPipeline

pipeline = TelemetryPipeline()

# Ingest raw list of Section 6 agent dictionaries
result = pipeline.run(
    raw_telemetry_batch,
    target_column="cpu_utilization_percent",
    forecast_horizon_steps=1,
)

print(f"Batch ID: {result.batch_id}")
print(f"Ingested: {result.ingestion.valid_count} valid, {result.ingestion.rejected_count} rejected")
print(f"Quality Score: {result.quality_report.quality_score:.2f}")
print(f"Training Matrix Shape: {result.train_dataset.X.shape}")
print(f"Features: {result.train_dataset.feature_names}")
```

### 5.2 Real-Time Inference Mode
```python
# Transform single live incoming sample using pre-fitted scaler
live_sample = [{
    "agent_id": "srv-prod-01",
    "timestamp": "2026-11-13T12:00:00Z",
    "cpu": {"utilization_percent": 68.5},
    "memory": {"utilization_percent": 72.0},
}]

inference_ds = pipeline.prepare_for_inference(
    live_sample,
    fitted_scaler=result.fitted_scaler,
    feature_columns=result.train_dataset.feature_names,
)
prediction_input = inference_ds.X.to_numpy()
```

---

## 6. Running Automated Tests

Run the telemetry pipeline test suite:
```powershell
# Windows PowerShell
.\venv\Scripts\python.exe -m pytest telemetry_pipeline/tests/ -v
```

```bash
# Linux
pytest telemetry_pipeline/tests/ -v
```

Run all project tests (**219 tests**):
```powershell
.\venv\Scripts\python.exe -m pytest -q
```
