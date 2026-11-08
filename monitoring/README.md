# GreenOps Infrastructure Monitoring Agent

An enterprise-grade, resilient telemetry agent built in Python for collecting, buffering, and dispatching real-time host infrastructure metrics (CPU, RAM, Disk, and Network). Designed as the foundational telemetry provider for the GreenOps energy estimation, carbon tracking, and optimization recommendation engines.

---

## Architecture Overview

The monitoring agent follows a decoupled, resilient architecture (**Architecture 2**):

```
monitoring/
├── config/                  # Settings and persistent host UUID management
│   └── settings.py
├── formatters/              # Pydantic v2 schemas and validation models
│   └── telemetry.py
├── collectors/              # Hardware extraction via abstract base classes
│   ├── base.py              # Resilient error-handling wrapper and BaseCollector
│   ├── cpu_collector.py     # Utilization, frequency, context switches, cores
│   ├── memory_collector.py  # RAM and swap allocation and percentages
│   ├── disk_collector.py    # Primary mount capacity and disk I/O metrics
│   └── network_collector.py # Stateful throughput (bps), packets, drops, errors
├── engine/                  # Scheduling and state management
│   ├── buffer.py            # Thread-safe ring buffer with backpressure eviction
│   └── scheduler.py         # Drift-compensated collection and dispatch coordinator
├── exporters/               # Delivery pipeline
│   ├── base.py              # Abstract BaseExporter
│   ├── http_exporter.py     # Primary HTTP ingestion with exponential backoff
│   └── file_exporter.py     # Local JSON Lines spooler for offline fallback
├── tests/                   # Pytest test suite with mocked hardware sensors
├── systemd/                 # Linux daemon service configurations
│   └── greenops-agent.service
├── requirements.txt         # Module dependencies
└── main.py                  # Daemon entry point with graceful signal teardown
```

### Key Technical Capabilities

1. **Persistent Machine Identity**: Generates a deterministic UUIDv5 derived from hardware signatures (`node`, `machine`, `processor`, `os`), cached in `.server_id` to prevent identifier drift across reboots.
2. **Defensive Extraction**: All metric collectors inherit from `BaseCollector` and utilize the `@safe_collector` decorator to catch `psutil.Error`, `PermissionError`, or missing virtual filesystem interfaces without crashing the daemon.
3. **Stateful Throughput**: `NetworkCollector` tracks temporal byte deltas across collection intervals to compute real-time transmission and reception throughput (`tx_throughput_bps` and `rx_throughput_bps`), with protections against negative deltas (counter wrap or interface reset).
4. **Drift-Compensated Polling**: `CollectionEngine` computes harvest and dispatch execution latency, adjusting sleep intervals to maintain precise sample intervals.
5. **Two-Tier Resilient Delivery**:
   - Primary: `HTTPExporter` sends JSON batches to the backend API using `requests.Session` with `urllib3` exponential retries for transient HTTP errors (500, 502, 503, 504).
   - Fallback: On network outage, `FileExporter` writes batches to local timestamped `.jsonl` files in `monitoring/data/fallback/` and automatically backfills them once upstream connectivity returns.

---

## Environment Variables

All settings can be configured via environment variables prefixed with `GREENOPS_`:

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `GREENOPS_POLLING_INTERVAL_SECONDS` | `60` | Telemetry polling cadence in seconds. |
| `GREENOPS_BUFFER_MAX_SIZE` | `1000` | In-memory ring buffer capacity before oldest-record eviction. |
| `GREENOPS_BACKEND_API_URL` | `http://localhost:8000/api/v1/telemetry` | Target HTTP endpoint for telemetry ingestion. |
| `GREENOPS_BACKEND_API_KEY` | `None` | Optional Bearer authorization token for API ingestion. |
| `GREENOPS_FALLBACK_EXPORT_DIR` | `monitoring/data/fallback` | Directory for offline `.jsonl` fallback spooling. |

---

## Setup & Virtual Environment Activation

### Windows (PowerShell)
```powershell
# 1. Create virtual environment
uv venv venv --python 3.11 --seed
# Or standard Python: py -3.11 -m venv venv

# 2. Activate virtual environment
.\venv\Scripts\Activate.ps1

# 3. Install dependencies
uv pip install -r monitoring/requirements.txt
```

### Linux / macOS (Bash)
```bash
# 1. Create virtual environment
python3 -m venv venv

# 2. Activate virtual environment
source venv/bin/activate

# 3. Install dependencies
pip install -r monitoring/requirements.txt
```

---

## How to Run

### 1. Manual Execution
Run the daemon entry point from the project root:
```bash
python -m monitoring.main
# or
python monitoring/main.py
```

To stop gracefully, press `Ctrl + C` (`SIGINT`). The agent catches the signal, drains remaining buffered telemetry, and closes network connections cleanly.

### 2. Single Diagnostic Harvest
Test extraction and print the live JSON payload:
```bash
python -c "from monitoring.engine.scheduler import CollectionEngine; engine = CollectionEngine(); print(engine._harvest_cycle().to_json(indent=2))"
```

### 3. Running the Test Suite
Execute unit tests with mocked hardware sensors:
```bash
pytest monitoring/tests/ -v
```

---

## Production Deployment (Linux Systemd)

To install and run the GreenOps Monitoring Agent as a systemd background service on Linux:

```bash
# 1. Copy service configuration to systemd directory
sudo cp monitoring/systemd/greenops-agent.service /etc/systemd/system/

# 2. Reload systemd daemon
sudo systemctl daemon-reload

# 3. Enable and start the agent service
sudo systemctl enable --now greenops-agent

# 4. Inspect agent logs and status
sudo systemctl status greenops-agent
sudo journalctl -u greenops-agent -f
```
