# GreenOps Common Resource & Telemetry Contract Specification
## Phase 1 Standard — Production Reference

**Version:** `1.1.0`  
**Status:** Canonical Production Baseline  
**Scope:** Universal Telemetry Contract across AWS, On-Premises Bare-Metal, Virtual Machines, and Prometheus Exporters.

---

## 1. Architectural Principle

GreenOps adheres to the strict architectural foundation:
> **ONE PLATFORM. ONE NORMALIZED TELEMETRY PIPELINE. MULTIPLE INFRASTRUCTURE ENVIRONMENTS.**

```
Infrastructure (AWS EC2 / On-Premises / Prometheus)
    │
    ▼
Collectors (BaseCollector -> DiscoveredResource)
    │
    ▼
Telemetry Normalization (CommonTelemetryPayload & NormalizedTelemetry)
    │
    ▼
Central Backend (FastAPI -> /api/v1/monitoring/metrics)
    │
    ▼
PostgreSQL Database (Managed strictly by Backend)
    │
    ▼
ML Engine & Optimization Recommendations (Human-in-the-loop MVP)
    │
    ▼
Frontend Dashboard
```

> **IMPORTANT DATABASE BOUNDARY:**  
> The monitoring agent **never** connects directly to the central PostgreSQL database. The backend is the sole owner of central persistence.

---

## 2. Resource Identity Model (`DiscoveredResource` & `ResourceIdentity`)

Every monitored infrastructure target is uniquely identified and classified before metrics are extracted.

### Conceptual Fields:

| Field Name | Type | Description | Mandatory | Validation Rule |
| :--- | :--- | :--- | :---: | :--- |
| `resource_id` | `str` | Canonical resource identifier. | **Yes** | Min length 1. AWS EC2: `^i-[0-9a-f]{8,17}$`. On-prem: Persistent UUIDv4. |
| `resource_name` | `str` | Human-readable label or hostname. | **Yes** | Min length 1. |
| `provider` | `str` / `ProviderType` | Underlying platform provider (`aws`, `onprem`, `local`, `azure`, `gcp`). | **Yes** | Standardized lowercase string or enum. |
| `environment` | `str` / `EnvironmentType`| Infrastructure tier (`cloud` or `onpremises`). | Optional | Standardized classification. |
| `resource_type`| `str` | Classification (`physical_server`, `virtual_machine`, `ec2_instance`, `container_host`). | **Yes** | Valid classification. |
| `region` | `str` | Cloud region or datacenter zone (e.g. `ap-south-1`, `us-east-1`). | Optional | Mandatory for AWS cloud, optional for on-premises. |
| `instance_type`| `str` | Sizing tier (e.g. `t3.micro`, `m5.large`). | Optional | Mandatory for cloud, optional for bare-metal. |
| `operating_system`| `str` | OS family (`windows`, `linux`, `darwin`). | Optional | Standardized lowercase string. |
| `status` | `str` | Operational health (`healthy`, `running`, `stopped`, `unknown`). | Optional | Default: `healthy`. |
| `metadata` | `dict` | Provider-specific properties (tags, hypervisor, chassis). | Optional | Structured JSON dictionary. |

---

## 3. Common Telemetry Model (`CommonTelemetryPayload`)

Universal telemetry envelope emitted by all collectors and normalization layers.

```json
{
  "resource_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "sample_id": "c1f7b02d-a128-4c12-b124-7890abcdef12",
  "timestamp": "2026-11-16T10:00:00Z",
  "source": "greenops_agent",
  "collection_method": "psutil",
  "interval_seconds": 60,
  "metrics": {
    "cpu_utilization_percent": 45.2,
    "memory_utilization_percent": 68.5,
    "disk_utilization_percent": 72.0,
    "network_in_bytes": 102400.0,
    "network_out_bytes": 204800.0,
    "disk_read_bytes": 512000.0,
    "disk_write_bytes": 256000.0,
    "network_download_bytes_per_sec": 1706.67,
    "network_upload_bytes_per_sec": 3413.33
  },
  "quality": {
    "cpu_utilization_percent": {
      "status": "VALID",
      "reason": null,
      "quality_flags": []
    }
  }
}
```

---

## 4. Canonical Metric Dictionary & Standard Units

| Subsystem | Canonical Metric Name | Standard Unit | Bounds / Expected Range | Description |
| :--- | :--- | :--- | :--- | :--- |
| **CPU** | `cpu_utilization_percent` | `percent` | `0.0` to `100.0` | Total processor consumption across all cores. |
| | `cpu_physical_cores` | `count` | $\ge 1$ | Physical CPU cores installed. |
| | `cpu_logical_cores` | `count` | $\ge 1$ | Logical CPU execution threads. |
| | `cpu_frequency_mhz` | `MHz` | $\ge 0.0$ | Operational CPU clock speed. |
| **Memory** | `memory_total_bytes` | `bytes` | $\ge 0$ | Total installed physical RAM. |
| | `memory_used_bytes` | `bytes` | $\ge 0$ | Occupied physical RAM. |
| | `memory_available_bytes` | `bytes` | $\ge 0$ | Free/reclaimable RAM for new processes. |
| | `memory_utilization_percent` | `percent` | `0.0` to `100.0` | Physical memory usage percentage. |
| **Disk** | `disk_total_bytes` | `bytes` | $\ge 0$ | Total primary volume capacity. |
| | `disk_used_bytes` | `bytes` | $\ge 0$ | Occupied storage on primary volume. |
| | `disk_free_bytes` | `bytes` | $\ge 0$ | Unoccupied storage on primary volume. |
| | `disk_utilization_percent` | `percent` | `0.0` to `100.0` | Primary volume space utilization percentage. |
| | `disk_read_bytes` | `bytes` | $\ge 0$ | Cumulative bytes read since boot. |
| | `disk_write_bytes` | `bytes` | $\ge 0$ | Cumulative bytes written since boot. |
| | `disk_read_bytes_per_sec` | `bytes_per_sec`| $\ge 0.0$ | Read transfer throughput rate. |
| | `disk_write_bytes_per_sec` | `bytes_per_sec`| $\ge 0.0$ | Write transfer throughput rate. |
| **Network** | `network_in_bytes` | `bytes` | $\ge 0$ | Cumulative ingress traffic volume. |
| | `network_out_bytes` | `bytes` | $\ge 0$ | Cumulative egress traffic volume. |
| | `network_download_bytes_per_sec`| `bytes_per_sec`| $\ge 0.0$ | Ingress throughput rate. |
| | `network_upload_bytes_per_sec` | `bytes_per_sec`| $\ge 0.0$ | Egress throughput rate. |
| | `network_packets_received` | `packets` | $\ge 0$ | Total received network packets. |
| | `network_packets_sent` | `packets` | $\ge 0$ | Total transmitted network packets. |
| **System** | `system_uptime_seconds` | `seconds` | $\ge 0$ | Elapsed time since host boot. |
| | `system_boot_time` | `datetime (UTC)` | ISO-8601 | Boot timestamp. |

---

## 5. Timestamp Handling Policy

1. **UTC Enforced**: All timestamps (`timestamp`, `collected_at`, `observed_at`) are stored as timezone-aware UTC datetime objects.
2. **Naive Conversion**: Any timezone-naive datetime is explicitly interpreted as UTC:
   ```python
   if dt.tzinfo is None:
       dt = dt.replace(tzinfo=timezone.utc)
   ```
3. **ISO-8601 Serialization**: Output strings format to ISO-8601 with trailing `Z` or `+00:00`.
4. **Collection vs. Observation Timestamps**:
   * `collected_at`: Instant when the GreenOps agent processed the reading.
   * `observed_at`: Exact measurement window reported by cloud or external provider (e.g. AWS CloudWatch).

---

## 6. Missing Values & Strict Data Quality

| Metric Status | Meaning | Action Taken |
| :--- | :--- | :--- |
| `VALID` | Successfully sampled and within valid physical bounds. | `value` populated; `quality.status = "VALID"`. |
| `MISSING` | Sensor unavailable, access denied, or hardware unsupported. | `value = None`; **never fabricated as synthetic zero**. |
| `INVALID` | Metric out of bounds (e.g. $>100\%$ or negative capacity). | `value = None`; diagnostic reason logged in `quality.reason`. |
| `STALE` | Sensor did not update since prior interval. | Flagged in `quality_flags = ["stale_reading"]`. |
| `ESTIMATED` | Value computed from rate extrapolation or hardware profile. | Flagged in `quality_flags = ["estimated"]`. |
| `NOT_SUPPORTED` | Infrastructure does not expose this metric (e.g. guest RAM on standard CloudWatch). | `value = None`; `quality.status = "NOT_SUPPORTED"`. |

### Zero vs. None:
* **Genuine Zero**: A completely idle network interface reporting `0.0` bytes transmitted is validly preserved as `0.0`.
* **Missing Value**: An inaccessible disk sensor or unsupported guest RAM reading is preserved strictly as `None`.

### Non-Finite Numbers:
* `NaN`, `+Infinity`, and `-Infinity` are strictly **rejected** via Pydantic model validation.

---

## 7. Provenance Tracking

Every payload maintains clear separation between **infrastructure platform** and **collection mechanism**:

| Infrastructure Environment | `provider` | `source` | `collection_method` |
| :--- | :--- | :--- | :--- |
| **On-Premises Physical Host** | `onprem` (or `local`) | `on_prem` | `psutil` |
| **On-Premises Virtual Machine** | `onprem` (or `local`) | `vm` | `psutil` |
| **AWS CloudWatch EC2** | `aws` | `cloud` | `boto3` |
| **Prometheus Exporter Target** | `onprem` / `aws` | `remote` / `prometheus` | `node_exporter` / `windows_exporter` |

---

## 8. Backend Ingestion & Compatibility Boundaries

1. **Backend Integration Endpoint**:
   * Method: `POST /api/v1/monitoring/metrics`
   * Schema: [`backend/app/schemas/monitoring.py`](file:///d:/GreenOps/GreenOps/backend/app/schemas/monitoring.py) (`MetricCreate`)
   * Transformer: `payload.to_backend_metric_dict()`
2. **Server Identity Normalization**:
   * The backend requires `server_id` to be a valid UUID.
   * `to_backend_metric_dict()` guarantees automatic, deterministic UUIDv5 resolution for any non-standard server identifier.
3. **Authentication**:
   * Protected by FastAPI JWT Bearer authentication (`Authorization: Bearer <token>`).
   * Configured in `.env` via `GREENOPS_AUTH_TYPE=bearer` and `GREENOPS_API_KEY=<jwt_token>`.
