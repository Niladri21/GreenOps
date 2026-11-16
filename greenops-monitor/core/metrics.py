"""GreenOps Monitor Canonical Metric Definitions and Unit Standards."""

from __future__ import annotations

from typing import Dict, Set

# Canonical Metric Names
METRIC_CPU_UTILIZATION_PERCENT = "cpu_utilization_percent"
METRIC_CPU_PHYSICAL_CORES = "cpu_physical_cores"
METRIC_CPU_LOGICAL_CORES = "cpu_logical_cores"
METRIC_CPU_FREQUENCY_MHZ = "cpu_frequency_mhz"

METRIC_MEMORY_TOTAL_BYTES = "memory_total_bytes"
METRIC_MEMORY_USED_BYTES = "memory_used_bytes"
METRIC_MEMORY_AVAILABLE_BYTES = "memory_available_bytes"
METRIC_MEMORY_UTILIZATION_PERCENT = "memory_utilization_percent"

METRIC_DISK_TOTAL_BYTES = "disk_total_bytes"
METRIC_DISK_USED_BYTES = "disk_used_bytes"
METRIC_DISK_FREE_BYTES = "disk_free_bytes"
METRIC_DISK_UTILIZATION_PERCENT = "disk_utilization_percent"

METRIC_NETWORK_BYTES_SENT = "network_bytes_sent"
METRIC_NETWORK_BYTES_RECV = "network_bytes_recv"
METRIC_NETWORK_PACKETS_SENT = "network_packets_sent"
METRIC_NETWORK_PACKETS_RECV = "network_packets_recv"
METRIC_NETWORK_UPLOAD_BPS = "network_upload_bytes_per_sec"
METRIC_NETWORK_DOWNLOAD_BPS = "network_download_bytes_per_sec"
METRIC_NETWORK_TOTAL_THROUGHPUT_BPS = "network_total_throughput_bytes_per_sec"

METRIC_SYSTEM_UPTIME_SECONDS = "system_uptime_seconds"
METRIC_SYSTEM_BOOT_TIME = "system_boot_time"

CANONICAL_UNITS: Dict[str, str] = {
    METRIC_CPU_UTILIZATION_PERCENT: "percent",
    METRIC_CPU_PHYSICAL_CORES: "count",
    METRIC_CPU_LOGICAL_CORES: "count",
    METRIC_CPU_FREQUENCY_MHZ: "MHz",
    METRIC_MEMORY_TOTAL_BYTES: "bytes",
    METRIC_MEMORY_USED_BYTES: "bytes",
    METRIC_MEMORY_AVAILABLE_BYTES: "bytes",
    METRIC_MEMORY_UTILIZATION_PERCENT: "percent",
    METRIC_DISK_TOTAL_BYTES: "bytes",
    METRIC_DISK_USED_BYTES: "bytes",
    METRIC_DISK_FREE_BYTES: "bytes",
    METRIC_DISK_UTILIZATION_PERCENT: "percent",
    METRIC_NETWORK_BYTES_SENT: "bytes",
    METRIC_NETWORK_BYTES_RECV: "bytes",
    METRIC_NETWORK_PACKETS_SENT: "packets",
    METRIC_NETWORK_PACKETS_RECV: "packets",
    METRIC_NETWORK_UPLOAD_BPS: "bytes_per_sec",
    METRIC_NETWORK_DOWNLOAD_BPS: "bytes_per_sec",
    METRIC_NETWORK_TOTAL_THROUGHPUT_BPS: "bytes_per_sec",
    METRIC_SYSTEM_UPTIME_SECONDS: "seconds",
    METRIC_SYSTEM_BOOT_TIME: "datetime",
}
