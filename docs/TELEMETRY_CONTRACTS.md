# GreenOps — Common Resource Contract & Telemetry Schema Specification
## Phase 1 Architecture & Integration Foundation

This document defines the unified resource and telemetry contracts for the **GreenOps Infrastructure Monitoring Agent**. It serves as the authoritative interface contract across all infrastructure sources (AWS EC2, on-premises physical bare-metal, virtual machines, and Prometheus/Node Exporter scrape targets) and establishes the ingestion contract with the central GreenOps backend.

---

## 1. Architectural Principle

```
ONE PLATFORM.
ONE NORMALIZED TELEMETRY PIPELINE.
MULTIPLE INFRASTRUCTURE ENVIRONMENTS.
```

```
[On-Premises Physical Servers] --(psutil)--------\
[On-Premises Virtual Machines] --(psutil)---------\
[AWS EC2 Cloud Instances]      --(boto3/CW)-------> [Normalization Engine] -> [Common Telemetry Payload] -> [Backend HTTPS Ingestion] -> [PostgreSQL]
[Prometheus / Node Exporter]   --(HTTP Scrape)---/
```

> [!IMPORTANT]
> **Database Ownership Boundary**: The monitoring agent **never** connects directly to the central PostgreSQL database. The backend API is the sole owner of the PostgreSQL persistence layer. The monitoring agent transmits authenticated, validated batches over HTTPS to the backend ingestion endpoint.

---

## 2. Resource Schema Contract (`DiscoveredResource` & `ResourceIdentity`)

The resource contract represents any monitored compute instance or physical host across cloud and on-premises environments.

### 2.1 Schema Definition

| Field | Type | Required | Description | Example Values |
| :--- | :--- | :---: | :--- | :--- |
| `resource_id` | `str` | **Yes** | Canonical unique identifier. Non-empty (`min_length=1`). | `i-0123456789abcdef0`, `550e8400-e29b-41d4-a716-446655440000` |
| `resource_name` | `str` | **Yes** | Human-readable label or display tag. | `prod-api-worker-01`, `db-master` |
| `provider` | `str` | **Yes** | Underlying infrastructure platform. | `aws`, `local`, `onprem`, `azure`, `gcp` |
| `environment` | `str` | Optional | High-level infrastructure tier. | `cloud`, `onpremises` |
| `resource_type` | `str` | **Yes** | Classification of compute resource. | `ec2_instance`, `physical_server`, `virtual_machine`, `node_exporter_target` |
| `region` | `str` | Optional | Geographic cloud region or datacenter zone (omitted for on-prem). | `ap-south-1`, `us-east-1` |
| `instance_type` | `str` | Optional | Sizing tier (omitted for bare-metal). | `t3.medium`, `c6g.xlarge` |
| `operating_system`| `str` | Optional | Operating system family. | `linux`, `windows` |
| `status` | `str` | Optional | Lifecycle/health state (default: `"healthy"`). | `running`, `stopped`, `healthy`, `degraded` |
| `metadata` | `dict` | Optional | Structured provider-specific key-value metadata. | `{"availability_zone": "ap-south-1a", "hypervisor": "kvm"}` |

### 2.2 Resource Identifier Validation Rules
1. **AWS EC2 Instances**: Validated against regex `^i-[0-9a-f]{8,17}$`.
2. **On-Premises Physical & Virtual Machines**: Persistent hardware UUID (v4) generated on first boot and cached in `settings.get_or_create_server_id()`.
3. **Hostnames**: Hostnames are recorded in metadata as descriptive network labels; **hostnames are never used as primary resource identifiers**.

---

## 3. Common Telemetry Model (`CommonTelemetryPayload`)

The ingestion telemetry payload standardizes metric observations across all sources into a predictable flat-metric format.

### 3.1 JSON Payload Specification

```json
{
    "resource_id": "i-0123456789abcdef0",
    "timestamp": "2026-11-12T10:00:00Z",
    "source": "aws_cloudwatch",
    "collection_method": "boto3",
    "interval_seconds": 300,
    "metrics": {
        "cpu_utilization_percent": 45.2,
        "memory_total_bytes": null,
        "memory_utilization_percent": null,
        "disk_total_bytes": 107374182400.0,
        "disk_utilization_percent": 68.5,
        "network_in_bytes": 1048576.0,
        "network_out_bytes": 2097152.0,
        "disk_read_bytes": 524288.0,
        "disk_write_bytes": 262144.0
    },
    "quality": {
        "cpu_utilization_percent": {"status": "VALID", "reason": null, "quality_flags": []},
        "memory_utilization_percent": {"status": "NOT_SUPPORTED", "reason": "Guest memory unavailable without CloudWatch agent", "quality_flags": []}
    },
    "sample_id": "8dac65ec-c84e-40c1-b480-ad5f654df565"
}
```

---

## 4. Standard Metric Dictionary & Units

### 4.1 Canonical Metric Names

| Domain | Canonical Name | Aliases Supported | Measurement Unit | Value Constraints |
| :--- | :--- | :--- | :--- | :--- |
| **CPU** | `cpu_utilization_percent` | - | `percent` | `0.0` to `100.0` |
| | `cpu_physical_cores` | - | `cores` | Integer $\ge 1$ |
| | `cpu_logical_cores` | - | `cores` | Integer $\ge 1$ |
| | `cpu_frequency_mhz` | - | `megahertz` | Float $\ge 0.0$ |
| **Memory** | `memory_total_bytes` | `ram_total_bytes` | `bytes` | Integer $\ge 0$ |
| | `memory_used_bytes` | `ram_used_bytes` | `bytes` | Integer $\ge 0$ |
| | `memory_available_bytes`| `ram_available_bytes`| `bytes` | Integer $\ge 0$ |
| | `memory_utilization_percent`| `ram_utilization_percent`| `percent` | `0.0` to `100.0` |
| **Disk** | `disk_total_bytes` | - | `bytes` | Integer $\ge 0$ |
| | `disk_used_bytes` | - | `bytes` | Integer $\ge 0$ |
| | `disk_free_bytes` | - | `bytes` | Integer $\ge 0$ |
| | `disk_utilization_percent`| - | `percent` | `0.0` to `100.0` |
| | `disk_read_bytes` | `disk_read_bytes_total` | `bytes` | Integer $\ge 0$ |
| | `disk_write_bytes` | `disk_write_bytes_total`| `bytes` | Integer $\ge 0$ |
| | `disk_read_bytes_per_sec`| - | `bytes_per_second` | Float $\ge 0.0$ |
| | `disk_write_bytes_per_sec`| - | `bytes_per_second` | Float $\ge 0.0$ |
| **Network**| `network_in_bytes` | `network_bytes_received_total` | `bytes` | Integer $\ge 0$ |
| | `network_out_bytes` | `network_bytes_sent_total` | `bytes` | Integer $\ge 0$ |
| | `network_packets_received`| `network_packets_received_total`| `packets` | Integer $\ge 0$ |
| | `network_packets_sent` | `network_packets_sent_total` | `packets` | Integer $\ge 0$ |
| | `network_download_bytes_per_sec` | - | `bytes_per_second` | Float $\ge 0.0$ |
| | `network_upload_bytes_per_sec` | - | `bytes_per_second` | Float $\ge 0.0$ |
| **System** | `system_uptime_seconds`| - | `seconds` | Float $\ge 0.0$ |
| | `system_boot_time` | - | ISO-8601 UTC timestamp | UTC datetime |
| | `system_hostname` | - | string | Hostname string |
| | `system_operating_system`| - | string | `"windows"`, `"linux"` |

---

## 5. Telemetry Validation & Missing Value Policy

1. **Zero Synthetic Fabrication**:
   - When a sensor is uninstalled, permissions are restricted, or an external provider does not expose a metric (e.g. guest RAM on bare AWS CloudWatch), the value **must be `None` (JSON `null`)**.
   - Under no circumstances will a missing metric be replaced with `0.0` or fake data.
2. **Genuine Zero Preservation**:
   - Zero traffic (`0` bytes sent) or idle storage I/O (`0` ops) is preserved as numerical `0.0` and marked `MetricQualityStatus.VALID`.
3. **Rejection of Non-Finite Numbers**:
   - `NaN`, `+Infinity`, and `-Infinity` are rejected by field validators with a `ValueError`.
4. **Data Quality Statuses (`MetricQualityStatus`)**:
   - `VALID`: Successfully observed and within physical bounds.
   - `MISSING`: Expected metric was not returned by the sensor.
   - `INVALID`: Metric was detected but fell outside permissible bounds.
   - `STALE`: Observation timestamp exceeds the configured freshness window (`freshness_threshold_seconds = 900`).
   - `ESTIMATED`: Computed via rate approximation or interpolation.
   - `NOT_SUPPORTED`: Feature is fundamentally unexposed by the underlying provider tier (e.g. guest memory on standard AWS EC2 without an in-guest agent).

---

## 6. Timestamp Policy

1. **Timezone Awareness**: All timestamps strictly require UTC timezone awareness (`tzinfo=timezone.utc`).
2. **Observation vs Collection**:
   - `timestamp` / `collected_at`: Instant when the GreenOps agent gathered or processed the sample.
   - `observed_at`: Exact timestamp supplied by the upstream provider (e.g. CloudWatch Metric Datapoint time or Prometheus scrape timestamp).
3. **Naive Datetime Normalization**: Naive timestamps are normalized to UTC explicitly rather than throwing unhandled exceptions.

---

## 7. Provenance Tracking

Every sample clearly differentiates:
- **`provider`**: Infrastructure platform (`aws`, `onprem`, `azure`, `gcp`, `local`).
- **`source`**: Telemetry origin stream (`greenops_agent`, `aws_cloudwatch`, `prometheus`, `remote`).
- **`collection_method`**: Specific extraction mechanism (`psutil`, `boto3`, `node_exporter`, `windows_exporter`).

---

## 8. Backend Integration Boundaries & Negotiation Points

### A. Backward Compatibility Guarantees
- The agent retains `SystemTelemetryPayload` and `NormalizedTelemetry` to ensure that local `CSVExporter` (34-column flat schema), local file fallback spoolers, and the ring buffer remain 100% operational.
- The `to_common_payload()` method bridges local host telemetry into the universal backend ingestion contract.

### B. Contracts Requiring Backend Agreement
1. **JSON Payload Format**: Confirm whether the backend endpoint `/api/v1/telemetry` expects `CommonTelemetryPayload` (flat `metrics` dict) or array-based `NormalizedTelemetry` (`List[NormalizedMetric]`).
2. **Authentication Protocol**: Confirm header key (default: `X-API-Key` or `Authorization: Bearer <token>`).
3. **Status Acknowledgement Schema**: The agent expects `{ "accepted": [...], "duplicate": [...], "rejected": [...] }` for two-phase commit queue drainage.

