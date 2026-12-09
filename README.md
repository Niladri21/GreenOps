<div align="center">

<img src="assets/repo-banner.svg" alt="GreenOps project banner" width="100%" />

**A Python-based infrastructure telemetry and sustainability platform.**

[![Repository](https://img.shields.io/badge/Source-GitHub-C6FF55?style=for-the-badge&labelColor=171316&logo=github&logoColor=white)](https://github.com/Niladri21/GreenOps)

</div>

---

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
│   ├── services/               # Telemetry network clients, retry managers, and rate limiters
│   ├── storage/                # Durable SQLite Outbox with Write-Ahead Logging (WAL)
│   └── tests/                  # 183-test automated monitoring verification suite
├── telemetry_pipeline/         # Data engineering, cleaning, normalization & feature extraction (28 tests)
├── optimization/               # Energy estimation, carbon tracking & scheduling (38 tests)
├── ml_engine/                  # Real-time machine learning inference & forecasting (35 tests)
├── greenops-monitor/           # Modular infrastructure monitoring agent (38 tests)
├── backend/                    # Central REST API service & database models
└── frontend/                   # Web user interface dashboard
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
.\venv\Scripts\Activate.ps1    # Windows (PowerShell)
# or source venv/bin/activate  # Linux

# Install core runtime dependencies
python -m pip install -r requirements.txt

# (Optional) Install development and test dependencies
python -m pip install -r requirements-dev.txt

# (Optional) Install AWS CloudWatch / EC2 integration dependencies
python -m pip install -r requirements-aws.txt

# Register unified CLI executable (greenops-agent)
python -m pip install --no-build-isolation -e . --no-deps

# Configure environment
cp .env.example .env
```

### Verification & Running the Monitoring Agent

```powershell
# Verify dependency consistency & run test suite
python -m pip check
python -m pytest -q

# Run one-shot collection test (verifies sensor harvesting and CSV export)
greenops-agent --once
# or: python main.py --once

# Run the monitoring daemon
greenops-agent
# or: python main.py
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

The GreenOps monitoring agent is validated by a 159-test automated pytest suite covering all components.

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
| **Ring Buffer & Engine** | `monitoring/tests/test_engine.py` | 8 | FIFO eviction, batch limits, ring buffer capacity, pipeline normalization |
| **Pydantic Validation** | `monitoring/tests/test_formatters.py` | 13 | Strict schema validation, boundary checks, immutability |
| **Infrastructure Integration**| `monitoring/tests/test_local_infrastructure.py` | 27 | Real host hardware extraction on Windows and Linux |
| **ML Time-Series Preprocessor**| `monitoring/tests/test_preprocessor.py` | 10 | Time-series rolling averages, lag features, min/max, imputation |
| **Prometheus & Node Exporter** | `monitoring/tests/test_prometheus_collector.py` | 42 | Scrape client, parser, counter state, mapper, scheduler integration |
| **Two-Phase Commit & Reliability**| `monitoring/tests/test_reliability.py` | 5 | Buffer retention on failure, shutdown flush, CSV mode safety |
| **Total** | | **159** | **100% Pass Rate** |

Detailed schema and integration specifications can be found in [docs/TELEMETRY_CONTRACTS.md](file:///d:/GreenOps/GreenOps/docs/TELEMETRY_CONTRACTS.md).

---

## 7. License

Licensed under the Apache License, Version 2.0. See LICENSE for details.
# 🌱 GreenOps
### Intelligent Hybrid Infrastructure Optimization & Sustainability Platform

**Project Architecture:** Hybrid Cloud + On-Premises  
**Initial Cloud Provider:** AWS  
**Backend:** Python + FastAPI  
**Database:** PostgreSQL  
**Frontend:** React  
**Development Team:** 5 Members

---

## 1. Project Overview

GreenOps is an intelligent infrastructure monitoring, optimization and sustainability platform designed to monitor cloud and on-premises infrastructure, identify resource inefficiencies, estimate energy consumption and carbon emissions, and generate actionable optimization recommendations.

The platform follows a **Hybrid Infrastructure Architecture**, supporting both:

- **Cloud Infrastructure:** AWS EC2, CloudWatch and cloud resource metadata.
- **On-Premises Infrastructure:** Physical servers, virtual machines and local infrastructure monitored through a custom Python agent and Prometheus/Node Exporter.

All infrastructure telemetry is normalized and processed through a centralized backend.

### Core Objectives

- Monitor cloud and on-premises infrastructure.
- Analyze CPU, memory, disk and network utilization.
- Predict resource utilization using machine learning.
- Detect abnormal infrastructure behavior.
- Identify underutilized resources.
- Recommend infrastructure optimization strategies.
- Estimate energy consumption and carbon emissions.
- Provide a unified sustainability dashboard.

---

## 2. System Architecture

```text
             INFRASTRUCTURE LAYER
          ┌────────────────────────┐
          │                        │
          │     AWS Cloud          │
          │  EC2 + CloudWatch      │
          │                        │
          └───────────┬────────────┘
                      │
          ┌───────────┴────────────┐
          │                        │
          │   On-Premises          │
          │ Servers + VMs          │
          │                        │
          └───────────┬────────────┘
                      │
                      ▼
             MONITORING LAYER
          ┌────────────────────────┐
          │ AWS Collector          │
          │ GreenOps Agent         │
          │ Prometheus Adapter     │
          └───────────┬────────────┘
                      │
                      ▼
             NORMALIZATION
                      │
                      ▼
              CENTRAL BACKEND
          ┌────────────────────────┐
          │       FastAPI          │
          │ Validation & Ingestion │
          │ Resource Registry      │
          │ PostgreSQL             │
          └───────────┬────────────┘
                      │
             ┌────────┴────────┐
             ▼                 ▼
       MACHINE LEARNING    OPTIMIZATION
       CPU Forecasting     Rightsizing
       Anomaly Detection   Energy Estimation
       Workload Analysis  Carbon Calculation
                          Recommendations
             │                 │
             └────────┬────────┘
                      ▼
                FRONTEND
          ┌────────────────────────┐
          │    React Dashboard     │
          │ Monitoring & Analytics │
          │ Recommendations        │
          │ Sustainability Reports │
          └────────────────────────┘
```

---

## 3. Team Structure & Responsibilities

The project is divided into five independent development modules.

### Member 1 — Frontend Developer

**Module:** `frontend/`

**Primary Responsibility:** Develop the user interface and centralized GreenOps dashboard.

**Technology Stack:**
- React.js
- JavaScript
- CSS / Tailwind CSS
- Charting libraries
- REST API integration

**Responsibilities:**
1. Design and develop the GreenOps dashboard.
2. Create cloud and on-premises infrastructure views.
3. Display real-time infrastructure monitoring data.
4. Visualize ML predictions and anomaly insights.
5. Develop optimization recommendation interfaces.
6. Create energy consumption and carbon emission dashboards.
7. Integrate frontend components with backend APIs.

**Expected Deliverables:**
- Unified dashboard.
- Infrastructure inventory interface.
- Monitoring visualization.
- ML insights interface.
- Optimization recommendation interface.
- Sustainability analytics dashboard.

---

### Member 2 — Backend Developer & Integration Coordinator

**Module:** `backend/`

**Primary Responsibility:** Develop the centralized backend responsible for data processing, API management, database operations and module integration.

**Technology Stack:**
- Python
- FastAPI
- Pydantic
- PostgreSQL
- SQLAlchemy

**Responsibilities:**
1. Develop REST APIs using FastAPI.
2. Implement shared Pydantic data schemas.
3. Build the infrastructure resource registry.
4. Implement secure AWS connection management.
5. Develop authenticated telemetry ingestion APIs.
6. Manage PostgreSQL database operations.
7. Integrate monitoring, ML and optimization modules.
8. Implement recommendation approval and audit logging.
9. Provide APIs for the frontend.

**Additional Responsibility:**
Coordinate shared integration contracts and ensure compatibility between all five modules.

**Expected Deliverables:**
- Backend API services.
- Database models and migrations.
- Authentication and authorization.
- Telemetry ingestion.
- Module integration.
- Recommendation approval workflow.

---

### Member 3 — Monitoring & Infrastructure Engineer

**Module:** `monitoring/`

**Primary Responsibility:** Collect infrastructure metrics from AWS and on-premises environments.

**Technology Stack:**
- Python
- Boto3
- psutil
- Prometheus
- Node Exporter

**Responsibilities:**

**AWS Monitoring**
1. Connect to AWS using Boto3.
2. Discover EC2 instances.
3. Collect CPU utilization.
4. Collect network metrics.
5. Collect disk I/O metrics.
6. Retrieve infrastructure metadata.

**On-Premises Monitoring**
1. Develop the GreenOps Python monitoring agent.
2. Collect CPU utilization.
3. Collect memory utilization.
4. Collect disk and network metrics.
5. Collect system and hardware information.
6. Integrate Prometheus and Node Exporter.

**Telemetry Processing**
1. Normalize cloud and on-premises metrics.
2. Validate timestamps and metric units.
3. Implement secure telemetry transmission.
4. Handle network failures and retries.
5. Maintain compatibility with the shared telemetry schema.

**Expected Deliverables:**
- AWS CloudWatch collector.
- On-premises monitoring agent.
- Prometheus adapter.
- Hybrid telemetry normalization.
- Secure telemetry transmission.

---

### Member 4 — Machine Learning Engineer

**Module:** `ml/`

**Primary Responsibility:** Develop intelligent analysis and predictive models for infrastructure utilization.

**Technology Stack:**
- Python
- pandas
- NumPy
- scikit-learn
- Forecasting libraries

**Responsibilities:**
1. Develop hybrid telemetry preprocessing.
2. Implement CPU utilization forecasting.
3. Implement memory utilization forecasting where sufficient data exists.
4. Develop anomaly detection.
5. Implement workload classification.
6. Analyze infrastructure utilization patterns.
7. Provide structured ML outputs.
8. Integrate ML inference with the backend.

**Expected Deliverables:**
- Data preprocessing pipeline.
- CPU forecasting model.
- Memory forecasting model.
- Anomaly detection engine.
- Workload classification model.
- ML inference pipeline.

---

### Member 5 — Optimization & Sustainability Engineer

**Module:** `optimization/`

**Primary Responsibility:** Develop infrastructure optimization algorithms, energy estimation, carbon accounting and sustainability recommendations.

**Technology Stack:**
- Python
- pandas
- NumPy
- Scientific calculation libraries

**Responsibilities:**

**Resource Optimization**
1. Develop underutilization detection.
2. Implement AWS resource rightsizing.
3. Identify on-premises resource consolidation opportunities.
4. Develop workload scheduling recommendations.

**Energy Estimation**
1. Estimate infrastructure energy consumption.
2. Develop hardware-based power estimation models.
3. Support measured power data when available.
4. Develop cloud energy estimation methodology.

**Carbon Calculation**
1. Calculate carbon emissions.
2. Integrate regional carbon intensity factors.
3. Account for PUE where applicable.
4. Maintain transparent calculation assumptions.

**Recommendation Engine**
1. Generate actionable optimization recommendations.
2. Include evidence, priority and confidence.
3. Estimate potential cost, energy and carbon savings when supported by data.
4. Integrate ML predictions as supporting evidence.

**Scenario Simulation**
1. Develop baseline infrastructure models.
2. Simulate resource consolidation.
3. Compare optimized and existing configurations.
4. Estimate potential improvements.

**Expected Deliverables:**
- Underutilization detection engine.
- AWS rightsizing engine.
- Energy estimation engine.
- Carbon emission calculator.
- Optimization recommendation engine.
- Hybrid scenario simulator.

---

## 4. Repository Structure

```text
GreenOps/
│
├── frontend/
│
├── backend/
│
├── monitoring/
│
├── ml/
│
├── optimization/
│
├── docs/
│   ├── architecture/
│   ├── integration/
│   └── development/
│
├── deployment/
│
├── docker-compose.yml
│
└── README.md
```

Each member is responsible for maintaining their module's README, tests, dependencies and implementation documentation.

The root README provides the overall project overview and team responsibilities.

---

## 5. Shared Development Guidelines

All team members must follow these rules:

1. Work primarily within your assigned module.
2. Follow the shared integration contracts.
3. Do not independently modify shared schemas without coordination.
4. Use synthetic telemetry during initial development.
5. Maintain consistent metric units and UTC timestamps.
6. Do not connect directly to PostgreSQL outside the backend.
7. Keep API keys and credentials outside source code.
8. Write tests for module functionality.
9. Document important implementation decisions.
10. Integrate modules incrementally.

### Important Architecture Rules

- The backend is the sole owner of central database operations.
- Monitoring collects and normalizes infrastructure telemetry.
- ML analyzes telemetry and returns structured predictions.
- Optimization consumes telemetry and optional ML insights.
- Frontend communicates with the backend through APIs.
- Infrastructure modifications require human approval.

---

## 6. Development Roadmap

| Phase | Focus |
|---|---|
| Week 1 | Architecture, integration contracts, basic collectors, backend foundation and frontend mockups |
| Week 2 | Hybrid monitoring, telemetry ingestion, ML models and initial optimization |
| Week 3 | Module integration, recommendations and sustainability analytics |
| Week 4 | Scenario simulation, testing, security review and Docker deployment |

All five members can begin development in parallel using synthetic data and agreed interfaces.

---

## 7. Final Project Vision

GreenOps aims to provide a centralized intelligence platform that helps organizations understand, monitor and optimize their infrastructure regardless of whether it runs in the cloud or on-premises.

**One Platform. Multiple Infrastructure Environments. Intelligent Optimization. Sustainable Computing.**

---

**GREENOPS — Optimize Infrastructure. Reduce Waste. Build Sustainably.**
