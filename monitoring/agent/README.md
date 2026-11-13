# GreenOps Infrastructure Monitoring Agent

Enterprise-grade infrastructure telemetry collection agent. Continuously harvests high-fidelity hardware metrics, validates schema boundaries, and delivers normalized telemetry batches to the GreenOps backend or local sinks with zero data loss.

---

## 1. Architecture Overview

```text
monitoring/agent/
├── __init__.py       # Public package API (exports MonitoringAgent, AgentState, main)
├── __main__.py       # Direct execution hook (`python -m monitoring.agent`)
├── agent.py          # MonitoringAgent controller (lifecycle, state, health checks)
├── cli.py            # Unified command-line interface
└── README.md         # Subpackage documentation
```

### Core Responsibilities:
- **Lifecycle Management**: Clean `start()`, `stop()`, `collect_once()` controls with thread-safe state transitions (`STOPPED`, `STARTING`, `RUNNING`, `ERROR`).
- **Configurable Sampling**: Configurable polling interval (default: 5 seconds), monotonic timing, and drift compensation.
- **Pre-Flight Health Checks**: Self-test diagnostic suite verifying CPU, Memory, Disk, Network, and System sensors before daemon startup.
- **Runtime Telemetry Diagnostics**: Real-time tracking of uptime, completed cycles, buffer depth, last harvest timestamp, and error rates.

---

## 2. CLI Usage

The agent can be executed as a command-line tool across Windows and Linux:

```bash
# Print agent version, host UUID, and platform metadata
python -m monitoring.agent version

# Run hardware sensor pre-flight diagnostics
python -m monitoring.agent check

# Display live agent status and host summary
python -m monitoring.agent status

# Capture a single telemetry snapshot and print JSON
python -m monitoring.agent collect-once

# Capture a single snapshot formatted as CommonTelemetryPayload
python -m monitoring.agent collect-once --common

# Start the continuous monitoring daemon (default 5s interval)
python -m monitoring.agent start

# Start with a custom 15-second collection interval
python -m monitoring.agent start --interval 15
```

---

## 3. Python API Integration

The `MonitoringAgent` can be integrated directly into Python applications or services:

```python
from monitoring.agent import MonitoringAgent

# 1. Initialize agent with custom sampling interval
agent = MonitoringAgent(interval_seconds=5)

# 2. Run pre-flight health check
health = agent.health_check()
print("Agent health:", health["status"])

# 3. Capture a single harvest snapshot
snapshot = agent.collect_once()
if snapshot:
    print("CPU utilization:", snapshot.cpu.usage_percent)

# 4. Start continuous collection in background thread
agent.start(background=True)

# 5. Check live status
status = agent.get_status()
print(f"Uptime: {status['uptime_seconds']}s, Total cycles: {status['total_cycles']}")

# 6. Graceful teardown
agent.stop()
```

---

## 4. Configuration Environment Variables

Configured via `.env` file or environment variables:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `MONITORING_INTERVAL` | `5` | Sampling interval frequency in seconds. |
| `BACKEND_API_URL` | `None` | Central backend telemetry ingestion URL. |
| `AGENT_ID` | `Auto (UUIDv5)` | Explicit host identifier override (cached in `.server_id`). |
| `AGENT_VERSION` | `1.0.0` | Release version of the monitoring agent. |
| `ENABLE_CPU` | `true` | Toggle CPU metric harvesting. |
| `ENABLE_MEMORY` | `true` | Toggle RAM and swap metric harvesting. |
| `ENABLE_DISK` | `true` | Toggle disk filesystem capacity and I/O harvesting. |
| `ENABLE_NETWORK` | `true` | Toggle network interface throughput and packet harvesting. |
| `ENABLE_SYSTEM` | `true` | Toggle static hardware metadata inventory harvesting. |
| `LOG_LEVEL` | `INFO` | Logging severity level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |

---

## 5. Verification & Testing

Run the automated agent test suite:

```bash
pytest monitoring/tests/test_agent.py -v
```
