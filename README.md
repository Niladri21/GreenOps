# GreenOps — Autonomous Cloud & Infrastructure Sustainability Platform

GreenOps is an enterprise-grade telemetry collection and infrastructure monitoring agent built in Python. Designed to run on bare-metal physical servers, developer workstations, virtual machines, and cloud instances (AWS EC2), GreenOps continuously harvests high-fidelity hardware metrics, scrapes external Prometheus/Node Exporter targets, and dispatches validated, normalized telemetry batches using a two-phase commit protocol to prevent data loss.

---

## 1. Architecture Overview

GreenOps enforces a decoupled, event-resilient architecture (**Architecture 2**):

```
GreenOps/
├── main.py                     # Root CLI entry point (delegates to monitoring.main.main)
├── requirements.txt            # Root dependencies mirror
├── pyproject.toml              # Project metadata & build tool configuration
├── pytest.ini                  # Pytest test discovery & execution configuration
├── .env.example                # Root environment variables template
├── .gitignore                  # Git repository exclusion and security hygiene rules
├── monitoring/                 # Core telemetry engine and collectors
│   ├── config/                 # Pydantic-Settings environment & server ID configuration
│   ├── formatters/             # Pydantic v2 telemetry schema contracts
│   ├── collectors/             # Infrastructure metric collection modules
│   │   ├── base.py             # BaseCollector abstract lifecycle & safe error wrapper
│   │   ├── cpu_collector.py    # Utilization %, frequency, cores, context switches
│   │   ├── memory_collector.py # RAM & swap capacities and allocation %
│   │   ├── disk_collector.py   # Multi-partition capacity & storage I/O
│   │   ├── network_collector.py# Stateful throughput (bps), packets, errors
│   │   ├── hardware_collector.py# Hardware inventory cache (TTL-backed)
│   │   ├── aws_collector.py    # AWS EC2 discovery & CloudWatch telemetry
│   │   ├── prometheus/         # Prometheus client, parser, state, and mapper
│   │   │   ├── client.py       # Connection-pooled HTTP scrape client (16MB ceiling)
│   │   │   ├── parser.py       # Exposition text/plain & OpenMetrics parser
│   │   │   ├── state.py        # Derivative rate calculator & counter reset detector
│   │   │   └── mapper.py       # Node Exporter & Windows Exporter metric translator
│   │   ├── prometheus_collector.py # Multi-target Prometheus scraper
│   │   └── registry.py         # Thread-safe collector registry
│   ├── engine/                 # Scheduling, buffering, and time-series preprocessing
│   │   ├── buffer.py           # Thread-safe ring buffer with backpressure eviction
│   │   ├── scheduler.py        # Two-phase commit collection & dispatch coordinator
│   │   └── preprocessor.py     # Leakage-free ML time-series feature engineering
│   ├── exporters/              # Telemetry export sinks
│   │   ├── base.py             # BaseExporter abstract interface
│   │   ├── csv_exporter.py     # Primary local historical CSV exporter
│   │   ├── file_exporter.py    # Local fallback JSONL spooler
│   │   └── http_exporter.py    # Authenticated HTTPS batch exporter
│   └── tests/                  # 137-test automated verification suite
├── backend/                    # Backend API service (planned / placeholder)
├── frontend/                   # Web user interface (planned / placeholder)
├── ml/                         # Machine learning modeling (planned / placeholder)
└── optimization/               # Resource right-sizing and green scheduling (planned)
```

---

## 2. Quickstart & Installation

### Prerequisites
- Python 3.11+
- Virtual environment (recommended: `venv` or `uv`)
- Windows 11 / Windows Server or Linux (Debian, Ubuntu, RHEL)

### Environment Setup

```bash
# Clone the repository
git clone https://github.com/GreenOps/GreenOps.git
cd GreenOps

# Create and activate virtual environment
python -m venv venv
.\venv\Scripts\activate      # Windows (PowerShell)
# or source venv/bin/activate  # Linux

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
```

### Running the Monitoring Agent

```bash
# Run using root entry point
python main.py

# Or run directly via monitoring module
python -m monitoring.main
```

---

## 3. Prometheus & Node Exporter Integration

GreenOps includes native HTTP scraping and exposition parsing for Prometheus and Node Exporter / Windows Exporter endpoints without requiring an external Prometheus server.

### Configuration (`.env`)

```ini
# Enable Prometheus target scraping
PROMETHEUS_ENABLED=true
PROMETHEUS_SCRAPE_INTERVAL_SECONDS=15
PROMETHEUS_SCRAPE_TIMEOUT_SECONDS=10.0
PROMETHEUS_MAX_RESPONSE_BYTES=16777216

# Single target shorthand:
PROMETHEUS_TARGET_HOST=http://localhost:9100/metrics

# Or multi-target JSON array:
PROMETHEUS_TARGETS=[{"target_id":"srv-node-01","host":"192.168.1.50","port":9100,"operating_system":"linux"},{"target_id":"win-worker-01","host":"192.168.1.51","port":9182,"operating_system":"windows","profile":"windows_exporter"}]
```

### Scraping & Parsing Pipeline
1. **`PrometheusScrapeClient`**: Streams HTTP/HTTPS response body with size limit enforcement (16 MB ceiling) and `Accept` header content negotiation.
2. **`PrometheusTextParser`**: Parses Prometheus text format (0.0.4) and OpenMetrics, decoding HELP, TYPE, multi-dimensional labels, escaped characters, scientific notation, and timestamps.
3. **`CounterStateManager`**: Tracks counter values over time to compute true $\Delta t$ rates, detect counter resets, and purge stale series.
4. **`NodeExporterMapper`**: Translates raw Prometheus metric families into GreenOps canonical models (`CPUStats`, `MemoryStats`, `DiskStats`, `NetworkStats`, `HardwareStats`), excluding virtual filesystems (`tmpfs`, `overlay`) and loopback interfaces (`lo`).

---

## 4. Telemetry Integrity & Reliability

- **Two-Phase Commit Dispatch**: Telemetry samples are buffered in memory and are **never removed** until the destination exporter explicitly acknowledges a successful delivery.
- **Failover Spooling**: If the primary HTTPS exporter encounters connectivity or non-retryable server failures, telemetry batches automatically fall back to local disk spooling (`monitoring/data/fallback/spool_*.jsonl`).
- **Zero Synthetic Fabrication**: Missing metrics or unqueryable sensors are preserved as `None` rather than fabricated as zeros or synthetic data.
- **Windows Socket Protection**: When running in standalone CSV export mode (`PRIMARY_EXPORTER=csv`), the agent completely disables HTTP socket allocations, preventing `WinError 10061` connection failures on standalone nodes.

---

## 5. Security & Repository Hygiene

- **Sensitive Secret Masking**: Passwords, API keys, and bearer tokens are strictly masked in logs and configuration using `pydantic.SecretStr` and URL redaction regexes.
- **TLS & Certificate Validation**: HTTPS exporter enforces TLS verification and supports enterprise custom CA bundles (`TLS_CA_BUNDLE`).
- **Hardened `.gitignore`**: All runtime data spools (`**/data/spool/`, `**/data/fallback/`), persistent hardware identity files (`*.server_id`), temporary trash venvs, and sensitive `.env` files are strictly excluded and untracked from Git.

---

## 6. Verification & Automated Testing

The GreenOps monitoring agent is validated by a 152-test automated pytest suite covering all components.

```bash
# Run the full test suite
pytest -v

# Run with coverage report
pytest --cov=monitoring --cov-report=term-missing
```

| Test Suite | File | Tests | Coverage Scope |
| :--- | :--- | :---: | :--- |
| **Common Contracts & Schemas** | `monitoring/tests/test_common_contracts.py` | 15 | Universal telemetry payload, resource identity, NaN/Inf rejection, units |
| **Base & Registry** | `monitoring/tests/test_base_and_registry.py` | 15 | BaseCollector contracts, AWS collector, registry error isolation |
| **Hardware Collectors** | `monitoring/tests/test_collectors.py` | 7 | CPU, Memory, Disk, Network collectors with psutil mocking |
| **Delivery Security** | `monitoring/tests/test_delivery_security.py` | 18 | Auth headers, TLS CA bundles, secret scrubbing, backpressure |
| **Ring Buffer & Engine** | `monitoring/tests/test_engine.py` | 5 | FIFO eviction, batch limits, ring buffer capacity |
| **Pydantic Validation** | `monitoring/tests/test_formatters.py` | 13 | Strict schema validation, boundary checks, immutability |
| **Infrastructure Integration**| `monitoring/tests/test_local_infrastructure.py` | 27 | Real host hardware extraction on Windows and Linux |
| **ML Time-Series Preprocessor**| `monitoring/tests/test_preprocessor.py` | 5 | Time-series rolling averages, lag features, leakage prevention |
| **Prometheus & Node Exporter** | `monitoring/tests/test_prometheus_collector.py` | 42 | Scrape client, parser, counter state, mapper, scheduler integration |
| **Two-Phase Commit & Reliability**| `monitoring/tests/test_reliability.py` | 5 | Buffer retention on failure, shutdown flush, CSV mode safety |
| **Total** | | **152** | **100% Pass Rate** |

Detailed schema and integration specifications can be found in [docs/TELEMETRY_CONTRACTS.md](file:///d:/GreenOps/GreenOps/docs/TELEMETRY_CONTRACTS.md).

---

## 7. License

Licensed under the Apache License, Version 2.0. See LICENSE for details.
