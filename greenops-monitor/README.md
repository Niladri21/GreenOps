# GreenOps Infrastructure Monitoring Agent (`greenops-monitor`)

A production-grade, modular, real-time Python telemetry collection agent designed to run autonomously on physical and virtual servers. The agent harvests host-level compute, memory, filesystem, and network telemetry, enforces strict Pydantic validation boundaries, stores pending measurements in a durable local SQLite outbox during network disconnections, and dispatches batched payloads to the GreenOps central backend REST API.

---

## Architecture Overview

```text
Host Subsystems (CPU, RAM, Disks, Network, OS)
       │
       ▼
Collectors (psutil-based, zero synthetic data)
       │
       ▼
Core Validation & Telemetry Schema (Pydantic v2, UTC, Strict Bounds)
       │
       ├─────────────────────────────────┐
       ▼                                 ▼
Local SQLite Outbox (WAL Mode)    Historical CSV Exporter
       │                                 │
       ▼                                 ▼
Backend REST Client (HTTP)       ML Preprocessing Pipeline
       │                         (Cleaning, Features, Time-Series Split)
       ▼
GreenOps Central Backend API
       │
       ▼
PostgreSQL / TimescaleDB
```

---

## Directory Structure

```text
greenops-monitor/
├── agent/
│   ├── __init__.py           # Subpackage exports
│   ├── main.py               # CLI daemon entrypoint & signal handler
│   ├── scheduler.py          # Monotonic drift-compensated collection scheduler
│   └── config.py             # Pydantic Settings & environment loader
│
├── collectors/
│   ├── __init__.py           # Subpackage exports
│   ├── cpu.py                # CPU utilization, cores, operational frequency
│   ├── memory.py             # Physical RAM capacity, usage, available bytes
│   ├── disk.py               # Primary mount & multi-partition storage volumes
│   ├── network.py            # Stateful monotonic upload/download throughput & NICs
│   └── system.py             # Server UUID, hostname, OS platform, boot & uptime
│
├── core/
│   ├── __init__.py           # Subpackage exports
│   ├── identity.py           # Persistent host UUID generator
│   ├── metrics.py            # Canonical telemetry units and metadata constants
│   ├── models.py             # Immutable Pydantic models & flatten converters
│   └── validator.py          # Value range, non-negative, and NaN/Inf guardrails
│
├── storage/
│   ├── __init__.py           # Subpackage exports
│   ├── local_queue.py        # Durable SQLite WAL outbox with two-phase reservation
│   ├── csv_export.py         # Thread-safe incremental CSV dataset writer
│   └── csv_import.py         # Historical dataset loader & schema validator
│
├── backend/
│   ├── __init__.py           # Subpackage exports
│   ├── client.py             # REST API HTTP client with batching and health probes
│   ├── authentication.py     # HTTP header builder for JWT Bearer & API keys
│   └── retry.py              # Exponential backoff with random jitter calculation
│
├── preprocessing/
│   ├── __init__.py           # Subpackage exports
│   ├── cleaning.py           # Infinite value filtering, bounding, & deduplication
│   ├── features.py           # Temporal calendar signals, lag, & rolling window stats
│   └── dataset.py            # Chronological time-series train/test dataset partition
│
├── tests/
│   ├── __init__.py           # Test package marker
│   ├── test_collectors.py    # Hardware metrics acquisition & sensor failure tests
│   ├── test_network.py       # Throughput delta math & counter reset tests
│   ├── test_validator.py     # Guardrail boundaries & NaN/Inf rejection tests
│   ├── test_storage.py       # SQLite transactions, outbox rollback, & CSV tests
│   ├── test_backend.py       # REST client, retry backoff, & auth header tests
│   └── test_preprocessing.py # Feature extraction & time-series split tests
│
├── data/
│   ├── samples/              # Sample telemetry payloads
│   └── exports/              # Historical CSV exports
│
├── logs/                     # Local diagnostic application logs
│
├── .env.example              # Environment variable configuration template
├── .gitignore                # Git exclusions (credentials, databases, caches)
├── requirements.txt          # Python package dependencies
└── README.md                 # Project documentation
```

---

## Prerequisites & Installation

### 1. System Requirements
- Python 3.11+
- Windows 11 / Windows Server or Linux (Ubuntu 20.04+, Debian 11+, RHEL 8+)
- PowerShell (Windows) or Bash (Linux)

### 2. Environment Setup (PowerShell on Windows)

```powershell
# Navigate to project directory
cd D:\GreenOps\GreenOps\greenops-monitor

# Create an isolated Python virtual environment
python -m venv venv

# Activate the virtual environment
.\venv\Scripts\Activate.ps1

# Upgrade pip
python -m pip install --upgrade pip

# Install dependencies
pip install -r requirements.txt
```

---

## Configuration

Copy `.env.example` to `.env` and configure your environment settings:

```powershell
Copy-Item .env.example .env
```

### Configuration Variables

| Variable | Default Value | Description |
| :--- | :--- | :--- |
| `MONITORING_INTERVAL` | `60` | Measurement collection interval in seconds. |
| `BACKEND_URL` | *None* | Central backend REST API URL (e.g. `http://localhost:8000`). |
| `API_KEY` | *None* | Authentication token (Bearer JWT or API key). |
| `SERVER_ID` | *Auto-generated* | Host UUID override. If omitted, persisted to `data/server_id.txt`. |
| `BATCH_SIZE` | `50` | Maximum metric samples sent per HTTP batch. |
| `REQUEST_TIMEOUT` | `10.0` | HTTP request timeout in seconds. |
| `MAX_RETRIES` | `5` | Maximum retry attempts for transient errors before outbox queuing. |
| `LOG_LEVEL` | `INFO` | Application logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `DATABASE_PATH` | `data/greenops_queue.db` | Local SQLite durable outbox database location. |
| `CSV_EXPORT_PATH` | `data/exports/historical_telemetry.csv` | Historical CSV export path. |

> **Offline Operation**: If `BACKEND_URL` is omitted, the monitoring agent operates seamlessly in offline mode, recording all measurements to the local SQLite outbox and historical CSV file without crashing.

---

## Running the Monitoring Agent

### Single Diagnostic Collection Run (`--once`)
Executes a single end-to-end collection cycle, prints metrics summary, and exits:

```powershell
python -m agent.main --once
```

### Continuous Background Monitoring Daemon
Runs the continuous monitoring loop according to `MONITORING_INTERVAL`:

```powershell
python -m agent.main
```

### Overriding Settings via CLI Flags

```powershell
# Run with 10-second interval and specify backend URL
python -m agent.main --interval 10 --backend http://192.168.1.100:8000
```

---

## Testing & Quality Verification

Run the comprehensive pytest test suite:

```powershell
# Run all greenops-monitor unit tests
pytest tests/ -v

# Run with test coverage report
pytest tests/ --cov=. --cov-report=term-missing
```

---

## Machine Learning Pipeline Integration

The `preprocessing` package provides utilities for transforming raw historical CSV files into predictive machine learning features:

```python
from storage.csv_import import CSVImporter
from preprocessing.dataset import build_feature_matrix, split_time_series_dataset

# 1. Ingest historical telemetry
df = CSVImporter.load_dataframe("data/exports/historical_telemetry.csv")

# 2. Build leakage-free feature matrix (lags, rolling stats, temporal signals)
feature_df = build_feature_matrix(df, lags=[1, 2, 5], windows=[3, 10])

# 3. Chronological time-series train/test partition
X_train, X_test, y_train, y_test = split_time_series_dataset(
    feature_df,
    target_col="cpu_usage_percent",
    test_ratio=0.2,
)
```

---

## Reliability & Resiliency Guarantees

1. **Zero Synthetic Metric Fabrication**: Missing or unsupported sensors emit explicit `None` values. The agent never fabricates values or substitutes zero for missing readings.
2. **Durable Local Outbox**: When backend connectivity drops, telemetry is automatically accumulated in `data/greenops_queue.db` using SQLite Write-Ahead Logging (WAL).
3. **No Database Direct Connections**: The monitoring agent never connects directly to PostgreSQL. The central backend owns database transactions.
4. **Drift-Compensated Monotonic Clock**: The collection loop calculates execution latency on every cycle and subtracts it from sleep timers, preventing cumulative clock drift over months of uptime.
5. **Disk Quota Safeguards**: SQLite outbox automatically prunes the oldest records if database size exceeds storage limits, preventing host disk exhaustion.
