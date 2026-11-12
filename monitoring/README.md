# GreenOps Local Infrastructure Monitoring Agent
## Production Architecture & Operational Reference Manual

An enterprise-grade, resilient local infrastructure telemetry collection agent built in Python. Designed to run on bare-metal physical servers, workstations, and inside virtual machines (guest OS) to collect real-time system metrics, validate data models, buffer records in memory, and export to historical CSV or HTTP endpoints with zero data loss.

---

## 1. Monitoring Architecture

The monitoring agent implements a decoupled, event-resilient architecture (**Architecture 2**):

```
monitoring/
├── agent/                   # Agent Controller & CLI (MonitoringAgent, lifecycle, check)
│   ├── __init__.py          # Public API (MonitoringAgent, AgentState, main)
│   ├── __main__.py          # Direct execution hook (`python -m monitoring.agent`)
│   ├── agent.py             # MonitoringAgent orchestrator class
│   └── cli.py               # Command-line interface (`start`, `check`, `status`, etc.)
├── config/                  # Settings and persistent host UUID management
│   └── settings.py          # pydantic-settings environment configuration
├── formatters/              # Pydantic v2 schemas and validation models
│   ├── telemetry.py         # Telemetry contracts (SystemTelemetryPayload, CommonTelemetryPayload)
│   └── normalizer.py        # Metric dictionary & alias mapping
├── collectors/              # Extraction layer implementing BaseCollector
│   ├── __init__.py          # Subpackage exports
│   ├── base.py              # BaseCollector contract and safe_collector decorator
│   ├── cpu_collector.py     # Utilization, frequency, context switches, cores, architecture
│   ├── memory_collector.py  # RAM and swap allocation and percentages
│   ├── disk_collector.py    # Multi-partition capacity and cumulative disk I/O metrics
│   ├── network_collector.py # Stateful per-NIC throughput (bps), packets, drops, errors
│   ├── hardware_collector.py# Cached static hardware and system inventory
│   ├── aws_collector.py     # Optional AWS EC2 discovery & CloudWatch telemetry
│   └── registry.py          # CollectorRegistry thread-safe orchestration
├── services/                # Backend Transmission & Network Resilience
│   ├── __init__.py          # Services exports (TelemetryClient, RetryManager)
│   ├── telemetry_client.py  # Authenticated HTTP/HTTPS client
│   └── retry_manager.py     # Jittered exponential backoff & status classification
├── engine/                  # Scheduling, buffering, and time-series preprocessing
│   ├── buffer.py            # Thread-safe ring buffer with backpressure eviction
│   ├── scheduler.py         # Two-phase commit collection and dispatch coordinator
│   └── preprocessor.py      # ML time-series preprocessor (leakage-free rolling/lags)
├── exporters/               # Delivery pipeline
│   ├── base.py              # Abstract BaseExporter
│   ├── csv_exporter.py      # Standalone historical CSV export sink (primary local)
│   ├── file_exporter.py     # Local JSON Lines spooler for offline fallback
│   └── http_exporter.py     # Centralized HTTP ingestion with exponential backoff
├── tests/                   # 173-test automated pytest verification suite
│   ├── test_agent.py        # MonitoringAgent lifecycle, health, and CLI tests
│   ├── test_services.py     # TelemetryClient and RetryManager tests
│   ├── test_local_infrastructure.py # Multi-partition, per-NIC throughput, hardware cache
│   ├── test_base_and_registry.py   # Base contracts, AWS collector, and registry tests
│   ├── test_collectors.py          # Hardware extractors with mocked psutil
│   ├── test_engine.py              # Ring buffer operations and FIFO limits
│   ├── test_formatters.py          # Pydantic v2 strict schema validations
│   ├── test_preprocessor.py        # Time-series ML feature engineering tests
│   └── test_reliability.py         # Two-phase commit buffer retention tests
├── systemd/                 # Linux daemon service configurations
│   └── greenops-agent.service
├── requirements.txt         # Module dependencies
└── main.py                  # Daemon entry point with graceful signal teardown
```

---

## 2. Collector Responsibilities

Every collector inherits from `BaseCollector` and implements the standard lifecycle:
`discover()` $\rightarrow$ `collect(resource)` $\rightarrow$ `validate(metrics)` $\rightarrow$ `CollectorResult`.

| Collector | Source Module | Primary Responsibility | Bound Schema |
| :--- | :--- | :--- | :--- |
| **`CPUCollector`** | `collectors/cpu_collector.py` | Non-blocking CPU percentage, per-core utilization, core topology, clock frequency, context switches, interrupts, architecture. | `CPUStats` |
| **`MemoryCollector`** | `collectors/memory_collector.py` | Physical RAM distribution (total, used, available, percentage) and virtual swap memory. | `MemoryStats` |
| **`DiskCollector`** | `collectors/disk_collector.py` | Multi-partition capacity discovery, volume space utilization, and cumulative storage I/O. | `DiskStats` |
| **`NetworkCollector`** | `collectors/network_collector.py` | Per-interface packet counters, upload/download/total throughput (bps), loopback filtering, link speed. | `NetworkStats` |
| **`HardwareCollector`** | `collectors/hardware_collector.py` | Static hardware metadata inventory (hostname, OS, processor, RAM, disk/NIC inventories, virtualization) with TTL caching. | `HardwareStats` |
| **`AWSCollector`** | `collectors/aws_collector.py` | Cloud infrastructure monitoring (EC2 instance discovery and CloudWatch metrics). | `AWSEC2Stats` |
| **`PrometheusCollector`** | `collectors/prometheus_collector.py` | Direct HTTP/HTTPS scraping and exposition parsing for Prometheus and Node Exporter / Windows Exporter endpoints. | `SystemTelemetryPayload` |

---

## 3. Metrics Collected

### CPU Metrics (`CPUStats`)
- `usage_percent`: Overall CPU utilization across all cores ($0.0 \dots 100.0\%$).
- `per_cpu_percent`: List of individual core utilization percentages.
- `logical_cores` & `physical_cores`: Count of threads and physical hardware cores.
- `frequency_mhz`: Operational clock frequency in Megahertz.
- `context_switches` & `interrupts`: Cumulative system switches and hardware interrupts since boot.
- `architecture`: CPU instruction set (e.g. `AMD64`, `x86_64`, `aarch64`).

### Memory Metrics (`MemoryStats`)
- `total_bytes`: Total installed physical RAM in bytes.
- `available_bytes`: RAM available for allocation without swapping in bytes.
- `used_bytes`: Physical RAM currently occupied in bytes.
- `usage_percent`: Overall memory utilization percentage.
- `swap_total_bytes`, `swap_used_bytes`, `swap_percent`: Configured swap capacity and usage (strictly `None` when unconfigured).

### Disk Metrics (`DiskStats` & `DiskPartitionStats`)
- `total_bytes`, `used_bytes`, `free_bytes`, `usage_percent`: Primary volume capacity.
- `mount_point`: Primary volume mount path (`C:\` or `/`).
- `device` & `fstype`: Primary storage block device and filesystem format.
- `read_bytes` & `write_bytes`: Cumulative bytes read and written to storage.
- `read_count` & `write_count`: Total physical I/O read and write operations.
- `partitions`: Complete list of `DiskPartitionStats` for all accessible mounted volumes.

### Network Metrics (`NetworkStats` & `NetworkInterfaceStats`)
- `bytes_sent` & `bytes_recv`: Cumulative network traffic in bytes across interfaces.
- `tx_throughput_bps`: Aggregate outbound network throughput in bytes/second.
- `rx_throughput_bps`: Aggregate inbound network throughput in bytes/second.
- `total_throughput_bps`: Combined network throughput in bytes/second.
- `packets_sent` & `packets_recv`: Total transmitted and received network packets.
- `err_in`, `err_out`, `drop_in`, `drop_out`: Transmission errors and dropped packets.
- `interfaces`: Complete list of `NetworkInterfaceStats` for each active network adapter.

---

## 4. Hardware Information Collected (`HardwareStats`)

- `hostname`: Network node name.
- `operating_system`: Platform family (`Windows`, `Linux`).
- `os_version`: Release and kernel build version.
- `machine_arch`: Instruction architecture (`AMD64`, `x86_64`).
- `processor`: CPU model name or brand string.
- `physical_cores` & `logical_cores`: Core topology.
- `frequency_mhz`: Baseline operational clock frequency.
- `total_memory_bytes`: Physical RAM capacity.
- `disk_inventory`: Discovered partition paths, devices, and filesystems.
- `network_inventory`: Monitored network adapters and IP/MAC families.
- `virtualization`: Best-effort hypervisor detection (`wsl`, `hyper-v`, `vmware`, `virtualbox`, `kvm`).
- `boot_time_utc`: UTC timestamp of last system boot.

---

## 5. Network Throughput Formulas

Throughput is calculated per network interface using monotonic temporal deltas ($\Delta t = t_1 - t_0$ in seconds, queried via `time.monotonic()`):

$$\text{Upload Throughput (bps)} = \frac{\text{bytes\_sent}_1 - \text{bytes\_sent}_0}{\Delta t}$$

$$\text{Download Throughput (bps)} = \frac{\text{bytes\_recv}_1 - \text{bytes\_recv}_0}{\Delta t}$$

$$\text{Total Throughput (bps)} = \text{Upload Throughput} + \text{Download Throughput}$$

### Throughput Invariants:
1. **Initial Measurement**: On the initial collection cycle, previous bytes are recorded as a baseline and throughput is reported as `None` (not an artificial `0.0`).
2. **Counter Wrap / Reset Recovery**: If an interface resets or the 32/64-bit kernel counter wraps ($\Delta\text{bytes} < 0$), throughput is defaulted to `0.0` rather than allowing negative rates.
3. **Sub-millisecond Guard**: If $\Delta t < 0.2\text{s}$, calculation is skipped to avoid division-by-zero spikes.
4. **Units**: Always bytes per second ($\text{Bps}$).

---

## 6. Disk Monitoring Strategy

1. **Volume Discovery**: Uses `psutil.disk_partitions(all=False)` to enumerate real, mounted filesystems.
2. **Virtual Filesystem Filtering**: Automatically filters pseudo and temporary filesystems (`squashfs`, `tmpfs`, `devtmpfs`, `overlay`, `iso9660`, `proc`, `sysfs`).
3. **Inaccessible Partition Isolation**: Handles permissions errors and unready drives (e.g. empty optical drive `WinError 21: The device is not ready`) without crashing the collector or failing other volumes.
4. **Primary Volume Selection**: Automatically selects `%SystemDrive%` on Windows or `/` on Linux, while permitting configuration overrides via `mount_point` or `DISK_EXCLUDED_MOUNTPOINTS`.
5. **Separation of Concerns**: Disk space capacity ($0.0 \dots 100.0\%$) is strictly separated from device physical I/O counters (`read_bytes`, `write_bytes`).

---

## 7. Telemetry Schema & Payload Structure

Every sample emitted by `CollectionEngine` conforms to `SystemTelemetryPayload`:

```json
{
  "sample_id": "c1f72b9a-4e3a-4a7b-a0f1-0941d24328b9",
  "server_id": "f5f77082-1d0a-5627-8b93-2cb978a31940",
  "timestamp_utc": "2026-11-09T12:00:00.123456+00:00",
  "hostname": "prod-server-01",
  "operating_system": "windows",
  "collection_interval_seconds": 60,
  "source": "on_prem",
  "cpu": {
    "usage_percent": 24.5,
    "per_cpu_percent": [22.0, 27.0],
    "logical_cores": 8,
    "physical_cores": 4,
    "frequency_mhz": 2400.0,
    "architecture": "AMD64"
  },
  "memory": {
    "total_bytes": 17179869184,
    "available_bytes": 8589934592,
    "used_bytes": 8589934592,
    "usage_percent": 50.0,
    "swap_total_bytes": 4294967296,
    "swap_used_bytes": 1073741824,
    "swap_percent": 25.0
  },
  "disk": {
    "mount_point": "C:\\",
    "total_bytes": 512000000000,
    "used_bytes": 256000000000,
    "free_bytes": 256000000000,
    "usage_percent": 50.0,
    "read_bytes": 104857600,
    "write_bytes": 209715200,
    "partitions": [
      {
        "device": "C:\\",
        "mount_point": "C:\\",
        "fstype": "NTFS",
        "total_bytes": 512000000000,
        "used_bytes": 256000000000,
        "free_bytes": 256000000000,
        "usage_percent": 50.0
      }
    ]
  },
  "network": {
    "bytes_sent": 5000000,
    "bytes_recv": 10000000,
    "tx_throughput_bps": 12500.0,
    "rx_throughput_bps": 25000.0,
    "interfaces": [
      {
        "interface_name": "Ethernet",
        "bytes_sent": 5000000,
        "bytes_recv": 10000000,
        "tx_throughput_bps": 12500.0,
        "rx_throughput_bps": 25000.0,
        "is_up": true,
        "speed_mbps": 1000
      }
    ]
  },
  "hardware": {
    "hostname": "prod-server-01",
    "operating_system": "Windows",
    "machine_arch": "AMD64",
    "processor": "Intel(R) Core(TM) i7-11800H @ 2.30GHz",
    "total_memory_bytes": 17179869184
  }
}
```

---

## 8. Sampling Interval & Time Compensation

- **Default Interval**: 60 seconds (configurable via `GREENOPS_POLLING_INTERVAL_SECONDS` or `GREENOPS_MONITORING_INTERVAL`).
- **Drift Compensation**: `CollectionEngine` measures the execution duration of harvest and transmission cycles using monotonic time and adjusts sleep intervals:
  $$\text{Sleep Duration} = \max\left(2.0, \text{polling\_interval} - \text{elapsed\_execution\_time}\right)$$
  This maintains precise collection cadence without clock drift.
- **Hardware Refresh TTL**: `HardwareCollector` uses a separate refresh interval (`HARDWARE_REFRESH_INTERVAL=3600`) to avoid redundant static system queries every cycle.

---

## 9. Missing-Value Behaviour (Zero Synthetic Fabrication)

GreenOps strictly enforces the **Zero Synthetic Fabrication** invariant:
1. **Sensor Absence**: If a sensor or counter is not present (e.g. unconfigured swap memory in containers, unqueryable CPU clock speed on VMs), the field is preserved as `None` or `null`.
2. **Never Convert None to 0**: Missing values are **never** converted to `0` or `0.0`. A CPU usage of `0.0%` means completely idle; a missing CPU measurement is `null` (or `np.nan` in pandas).
3. **Collector Failure**: If a collector throws an unhandled exception, `CollectionEngine` sets that specific sub-model to `None` and records a diagnostic warning, continuing the cycle for all remaining collectors.

---

## 10. Windows Installation

```powershell
# 1. Open PowerShell in D:\GreenOps\GreenOps\
# 2. Activate Python 3.11 virtual environment
.\venv\Scripts\Activate.ps1

# 3. Verify installed dependencies
.\venv\Scripts\python.exe -m pip install -r monitoring/requirements.txt
```

---

## 11. Linux Installation

```bash
# 1. Clone repository and navigate to root
cd GreenOps/

# 2. Create and activate virtual environment
python3.11 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -r monitoring/requirements.txt
```

---

## 12. Starting the Daemon

### Manual Execution (Foreground)
```powershell
# Windows PowerShell
.\venv\Scripts\python.exe monitoring/main.py

# Linux / macOS
python monitoring/main.py
```

### Graceful Teardown
Press `Ctrl + C` (`SIGINT`) or issue `SIGTERM`. The agent catches the signal, performs a final two-phase flush of buffered records to persistent storage, closes file handles, and halts safely.

---

## 13. Running Automated Tests

Run the full automated test suite (**173 tests across 21 test suites**):

```powershell
# Windows PowerShell
.\venv\Scripts\python.exe -m pytest monitoring/tests/ -v
```

```bash
# Linux
pytest monitoring/tests/ -v
```

To run targeted test modules:
```powershell
# Agent orchestrator and CLI tests
.\venv\Scripts\python.exe -m pytest monitoring/tests/test_agent.py -v

# Telemetry client and retry manager tests
.\venv\Scripts\python.exe -m pytest monitoring/tests/test_services.py -v

# System & hardware collector tests
.\venv\Scripts\python.exe -m pytest monitoring/tests/test_system.py -v
```

---

## 14. CSV Output Location & Format

- **Default Destination**: `monitoring/data/historical_telemetry.csv`
- **Configurable Override**: Set `GREENOPS_CSV_OUTPUT_PATH=data/exports/greenops_metrics.csv`.
- **Format**: Flat 34-column CSV schema with standard RFC-4180 escaping, atomic directory creation, and automatic headers.

---

## 15. Deploying Agents Inside Virtual Machines

To monitor virtual machines (VMs), install the GreenOps Monitoring Agent **inside the guest operating system**:
1. Install Python 3.11+ inside the guest OS (Windows Server, Ubuntu, RHEL, Debian).
2. Deploy the `GreenOps/monitoring/` package inside the guest.
3. Configure `GREENOPS_PRIMARY_EXPORTER_TYPE=csv` (for local standalone logging) or `http` (to ship to central backend).
4. Run as a background service:
   - **Linux VM**: Use the provided `monitoring/systemd/greenops-agent.service`.
   - **Windows VM**: Configure Windows Task Scheduler or Windows Service wrapper (NSSM).
5. The agent will automatically detect guest virtualization metadata (`virtualization: "kvm"`, `"vmware"`, `"hyper-v"`) and report accurate guest-level CPU, RAM, disk, and network utilization.

---

## 16. Current Platform Limitations

1. **Linux Virtual Filesystems**: Special filesystems like `debugfs` or NFS network shares may exhibit latency when queried with `disk_partitions(all=True)`. The collector uses `all=False` to safely query local physical storage only.
2. **Containerized Swap**: Inside Docker or Kubernetes containers without swap allocation, `swap_total_bytes` will safely report `None`.
3. **NIC Link Speed**: Virtual TAP/TUN adapters or VPN interfaces frequently do not report link speed via OS sockets (`speed_mbps` defaults to `None`).
4. **Non-Root Hardware Metadata**: On Linux systems running under unprivileged user accounts, DMI hardware tables (`/sys/class/dmi/id/*`) may be restricted; `HardwareCollector` falls back to `/proc/version` and standard POSIX system calls.

---

## 17. Secure Telemetry Transmission & Reliable Delivery System

GreenOps provides a zero-data-loss, authenticated telemetry transmission pipeline with local bounded fallback.

### 17.1 Transmission & Security Architecture
- **Mandatory HTTPS**: In production delivery modes (`cloud` or `hybrid`), unencrypted `http://` is strictly prohibited. Unencrypted HTTP is permitted only when `GREENOPS_ALLOW_INSECURE_HTTP=true` and the host is loopback (`127.0.0.1`, `localhost`).
- **TLS Certificate Verification**: Enforced by default (`GREENOPS_TLS_VERIFY=true`). Trusted private root CAs can be supplied via `GREENOPS_TLS_CA_BUNDLE=/path/to/ca.pem`.
- **Authentication Strategies**:
  - **API Key**: Sets `GREENOPS_AUTH_TYPE=api_key` and injects token via configurable header (default `X-API-Key`).
  - **Bearer Token**: Sets `GREENOPS_AUTH_TYPE=bearer` and injects `Authorization: Bearer <token>`.
- **Secret Redaction**: Pydantic `SecretStr` prevents tokens from leaking into representations or string dumps. `SecretRedactionFilter` scrubs credentials and Authorization headers from all application logs and exception messages.

### 17.2 Network Retry & Backoff Policy
- **Controlled Single-Layer Retry**: Directly managed in `HTTPExporter` with exponential backoff and randomized full jitter ($0.5 \times \text{delay}$ to $1.5 \times \text{delay}$).
- **Retryable Faults**: HTTP 408, 429, 500, 502, 503, 504, connection timeouts, and DNS errors.
- **Non-Retryable Faults**: HTTP 400, 404, 422.
- **Authentication Suspension**: HTTP 401 and 403 halt network retries immediately, preserving pending telemetry in the local spool queue until credentials are fixed.
- **Retry-After Compliance**: Automatically respects server-mandated rate-limiting delays from `Retry-After` headers.

### 17.3 Bounded Buffering & Local Spooling
- **In-Memory Backpressure**: `TelemetryBuffer` enforces `GREENOPS_BUFFER_MAX_SAMPLES=10000`. Supports configurable overflow policies (`reject` for strict backpressure preservation, or `evict_oldest`).
- **Durable JSONL Spooling**: When the backend is unreachable, batches are diverted to `monitoring/data/spool/spool_YYYYMMDD_HHMMSS_<id>.jsonl`.
- **File Size Rotation**: Spool files rotate when reaching `GREENOPS_SPOOL_MAX_FILE_BYTES=10485760` (10 MB).
- **Storage Quota Enforcement**: Bounded by `GREENOPS_SPOOL_MAX_BYTES=536870912` (512 MB). Applies backpressure before disk exhaustion.
- **Malformed Line Quarantine**: Corrupted records are isolated in `data/spool/quarantine/` without aborting healthy batch processing.
- **Two-Phase Spool Recovery & Replay**: When the primary exporter succeeds, `CollectionEngine` drains pending spool files in bounded batches and purges them only upon confirmed delivery.

---

## 18. Troubleshooting & Operational FAQ

### 18.1 Backend is Offline or Returning 5xx Errors
- **Behavior**: The agent logs retry attempts and falls back to saving telemetry into the local spool directory (`monitoring/data/spool/`).
- **Data Protection**: Telemetry is buffered in memory and spooled to disk with zero data loss.
- **Recovery**: Once the backend endpoint comes back online, the agent drains and replays spooled JSONL records automatically.

### 18.2 Permission Denied on Storage or Network Devices
- **Windows**: Normal user accounts can collect all standard metrics (CPU, RAM, Disks, Network IO). Advanced DMI motherboard serial lookups may yield generic fallback strings if WMI is restricted by group policy.
- **Linux**: Unprivileged accounts cannot read `/sys/class/dmi/id/*`. The agent handles `PermissionError` and falls back cleanly to `/proc/cpuinfo` and `/proc/version`.

### 18.3 Unmounted Drive or CD-ROM Prompts on Windows
- **Behavior**: If an unmounted drive letter or empty optical drive (`D:`, `E:`) is present, Windows may report an error when querying usage.
- **Mitigation**: `DiskCollector` handles `PermissionError` and `OSError` per-mount, ignoring unready drives and continuing to query physical fixed disks without interrupting the cycle.

### 18.4 High Sampling Frequency / Overhead Control
- **Default**: The default sampling interval is 5.0 seconds, consuming `< 0.2%` CPU and `~35 MB` RSS memory.
- **Tuning**: On constrained or edge hardware, increase `GREENOPS_COLLECTION_INTERVAL_SECONDS=15` or disable collectors selectively using `ENABLE_NETWORK=false`, etc.
