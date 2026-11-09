# GreenOps Infrastructure Monitoring Agent

An enterprise-grade, resilient infrastructure monitoring system built in Python for discovering, extracting, validating, buffering, and dispatching real-time telemetry across heterogeneous infrastructure sources (on-premises physical machines, Windows servers, Linux servers, and AWS cloud instances).

Designed as the foundational telemetry provider for the GreenOps energy estimation, carbon tracking, machine learning forecasting, and optimization recommendation engines.

---

## Architecture Overview

The monitoring agent follows a decoupled, resilient architecture (**Architecture 2**):

```
monitoring/
├── config/                  # Settings and persistent host UUID management
│   └── settings.py          # pydantic-settings environment configuration
├── formatters/              # Pydantic v2 schemas and validation models
│   └── telemetry.py         # Base contracts (DiscoveredResource, CollectorResult, TelemetryPayload)
├── collectors/              # Unified collection layer via abstract base classes
│   ├── __init__.py          # Subpackage exports
│   ├── base.py              # BaseCollector contract and safe_collector decorator
│   ├── cpu_collector.py     # Utilization, frequency, context switches, cores
│   ├── memory_collector.py  # RAM and swap allocation and percentages
│   ├── disk_collector.py    # Primary mount capacity and disk I/O metrics
│   ├── network_collector.py # Stateful throughput (bps), packets, drops, errors
│   ├── aws_collector.py     # AWS EC2 discovery & CloudWatch telemetry
│   └── registry.py          # CollectorRegistry thread-safe orchestration
├── engine/                  # Scheduling, buffering, and time-series preprocessing
│   ├── buffer.py            # Thread-safe ring buffer with backpressure eviction
│   ├── scheduler.py         # Two-phase commit collection and dispatch coordinator
│   └── preprocessor.py      # ML time-series preprocessor (leakage-free rolling/lags)
├── exporters/               # Delivery pipeline
│   ├── base.py              # Abstract BaseExporter
│   ├── http_exporter.py     # Primary HTTP ingestion with exponential backoff
│   ├── file_exporter.py     # Local JSON Lines spooler for offline fallback
│   └── csv_exporter.py      # Standalone historical CSV export sink
├── tests/                   # 48-test automated pytest verification suite
│   ├── test_base_and_registry.py # Base contracts, AWS collector, and registry tests
│   ├── test_collectors.py        # Hardware extractors with mocked psutil
│   ├── test_engine.py            # Ring buffer operations and FIFO limits
│   ├── test_formatters.py        # Pydantic v2 strict schema validations
│   ├── test_preprocessor.py      # Time-series ML feature engineering tests
│   └── test_reliability.py       # Two-phase commit buffer retention tests
├── systemd/                 # Linux daemon service configurations
│   └── greenops-agent.service
├── requirements.txt         # Module dependencies
└── main.py                  # Daemon entry point with graceful signal teardown
```

---

## Unified Collector Architecture

Every GreenOps collector inherits from `BaseCollector` ([monitoring/collectors/base.py](file:///d:/GreenOps/GreenOps/monitoring/collectors/base.py)) and adheres to a standardized lifecycle:

```
[ discover() ]  ──>  [ collect(resource) ]  ──>  [ validate(metrics) ]  ──>  [ CollectorResult ]
```

### Standard Interface Contract

1. **`discover() -> List[DiscoveredResource]`**:
   - Discovers available monitoring resources.
   - For on-premises systems, resolves deterministic UUIDv5 machine identification.
   - For cloud systems (e.g. AWS), queries infrastructure provider APIs (e.g. EC2 `DescribeInstances`).
   - Returns a list of standardized `DiscoveredResource` records.

2. **`collect(resource: Optional[DiscoveredResource] = None) -> Union[CollectorResult, Optional[Dict[str, Any]]]`**:
   - Extracts hardware or cloud metrics for the target resource.
   - Dual-mode compatible: supports both the unified runner and legacy direct harvest cycles.
   - Never fabricates missing metrics (preserves `None` when counters are unavailable).

3. **`validate(metrics: Dict[str, Any], resource_id: Optional[str]) -> Tuple[Dict, List[CollectorErrorRecord]]`**:
   - Validates metrics against the bound Pydantic `schema_model`.
   - Traps validation failures into structured `CollectorErrorRecord` objects (`error_code=VALIDATION_ERROR`).

4. **`run() -> List[CollectorResult]`**:
   - Coordinates discovery, collection, and validation.
   - **Per-Resource Fault Isolation**: A failure in one resource produces an error record (`COLLECTION_ERROR`) and never halts the execution of other resources.

---

## Discovered Resource Model

All monitoring resources are represented using the `DiscoveredResource` schema:

```json
{
  "resource_id": "i-0123456789abcdef0",
  "resource_type": "ec2_instance",
  "source": "cloud",
  "provider": "aws",
  "resource_name": "greenops-production-worker",
  "hostname": "ip-10-0-1-5.ap-south-1.compute.internal",
  "region": "ap-south-1",
  "operating_system": "linux",
  "metadata": {
    "instance_type": "t3.medium",
    "state": "running",
    "availability_zone": "ap-south-1a",
    "tags": {
      "Environment": "production"
    }
  }
}
```

---

## Collector Registry

The `CollectorRegistry` ([monitoring/collectors/registry.py](file:///d:/GreenOps/GreenOps/monitoring/collectors/registry.py)) enables dynamic registration and management of collectors without altering the core `CollectionEngine`:

```python
from monitoring.collectors.registry import CollectorRegistry
from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.aws_collector import AWSCollector

registry = CollectorRegistry()
registry.register(CPUCollector(), enabled=True)
registry.register(AWSCollector(region_name="ap-south-1"), enabled=True)

# Run batch collection across all active collectors
results = registry.run_all()
```

### Key Registry Guarantees:
- **Thread Safety**: All state changes and lookups are guarded by `threading.Lock()`.
- **Fault Isolation**: Unhandled exceptions in any collector are converted to error envelopes, ensuring other collectors run to completion.
- **Factory Helper**: `CollectorRegistry.create_default(include_aws=False)` generates standard production pipelines out-of-the-box.

---

## Time-Series ML Preprocessing

The `TelemetryMLPreprocessor` ([monitoring/engine/preprocessor.py](file:///d:/GreenOps/GreenOps/monitoring/engine/preprocessor.py)) prepares raw telemetry for machine learning forecasting models:

- **Zero Future Data Leakage**: All rolling statistics (`cpu_util_roll_5m`, `memory_util_roll_15m`) strictly face the past (`center=False`).
- **Multi-Server Isolation**: Lag features ($t-1, t-2$) and rolling windows are partitioned strictly by `server_id`.
- **Physical Boundary Enforcement**: Masks invalid percentages ($<0.0$ or $>100.0$) and negative counters as `np.nan`.
- **Provenance Retention**: Retains original telemetry columns alongside engineered features.

---

## Running the Automated Test Suite

The test suite consists of **48 automated tests** covering collectors, schemas, engine, reliability, and registry:

```powershell
# Windows PowerShell
.\venv\Scripts\python.exe -m pytest monitoring/tests/ -v
```

```bash
# Linux / macOS
pytest monitoring/tests/ -v
```

### Test Breakdown:
- `test_base_and_registry.py` (15 tests): BaseCollector lifecycle, AWS EC2 discovery, CloudWatch queries, and registry fault isolation.
- `test_collectors.py` (7 tests): psutil CPU, Memory, Disk, and Network hardware extraction.
- `test_engine.py` (4 tests): In-memory ring buffer FIFO eviction and batch limits.
- `test_formatters.py` (11 tests): Pydantic v2 strict validations and unknown field rejection (`extra="forbid"`).
- `test_preprocessor.py` (6 tests): Time-series ML data hygiene and leakage prevention.
- `test_reliability.py` (5 tests): Two-phase commit delivery, zero data loss on export failure, and graceful shutdown flushing.
