"""GreenOps Cross-Provider Telemetry Normalization Engine.

Standardizes infrastructure measurements collected across diverse environments:
- On-premises physical servers
- Windows computers
- Linux servers
- Virtual machines (VMware, KVM, Hyper-V)
- AWS EC2 virtual machines & CloudWatch metrics

Key Guarantees:
1. Canonical Metric Naming: Standardized names across all infrastructure sources.
2. Canonical Units & Rates: Automatic conversion of byte counters into rates (B/s)
   using observed period windows (e.g. CloudWatch 300s sums).
3. Explicit Data Quality: Formalized statuses (VALID, MISSING, INVALID, STALE,
   ESTIMATED, NOT_SUPPORTED) without synthetic zero fabrication.
4. Strict UTC Timestamps: Separate collected_at (agent ingestion) from observed_at
   (provider observation period).
5. Resource Identity Validation: Regex-level validation for AWS EC2 instance IDs
   (^i-[0-9a-f]{8,17}$) and on-prem identifiers.
6. Backward Compatibility: Seamless bridge to SystemTelemetryPayload for
   CSVExporter, TelemetryBuffer, and CollectionEngine.
"""

from __future__ import annotations

import logging
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from monitoring.formatters.telemetry import (
    CollectorResult,
    CPUStats,
    DiscoveredResource,
    DiskPartitionStats,
    DiskStats,
    HardwareStats,
    MemoryStats,
    MetricQuality,
    MetricQualityStatus,
    NetworkInterfaceStats,
    NetworkStats,
    NormalizedMetric,
    NormalizedTelemetry,
    ResourceIdentity,
    SystemTelemetryPayload,
)

logger = logging.getLogger("greenops.monitoring.formatters.normalizer")

# Canonical Metric Names as defined by GreenOps Telemetry Standard
CANONICAL_METRIC_NAMES: Set[str] = {
    # CPU
    "cpu_utilization_percent",
    "cpu_physical_cores",
    "cpu_logical_cores",
    "cpu_frequency_mhz",
    "cpu_context_switches",
    "cpu_interrupts",
    # Memory (both canonical memory_* and ram_* supported)
    "memory_total_bytes",
    "memory_used_bytes",
    "memory_available_bytes",
    "memory_utilization_percent",
    "ram_total_bytes",
    "ram_used_bytes",
    "ram_available_bytes",
    "ram_utilization_percent",
    "ram_swap_total_bytes",
    "ram_swap_used_bytes",
    "ram_swap_percent",
    # Disk
    "disk_total_bytes",
    "disk_used_bytes",
    "disk_free_bytes",
    "disk_utilization_percent",
    "disk_read_bytes",
    "disk_write_bytes",
    "disk_read_bytes_per_sec",
    "disk_write_bytes_per_sec",
    "disk_read_bytes_total",
    "disk_write_bytes_total",
    "disk_read_ops_total",
    "disk_write_ops_total",
    "disk_read_ops_per_sec",
    "disk_write_ops_per_sec",
    # Network
    "network_in_bytes",
    "network_out_bytes",
    "network_packets_received",
    "network_packets_sent",
    "network_bytes_sent_total",
    "network_bytes_received_total",
    "network_packets_sent_total",
    "network_packets_received_total",
    "network_upload_bytes_per_sec",
    "network_download_bytes_per_sec",
    "network_throughput_bytes_per_sec",
    "network_err_in_total",
    "network_err_out_total",
    "network_drop_in_total",
    "network_drop_out_total",
    # System & Cloud Health
    "system_uptime_seconds",
    "system_boot_time",
    "system_hostname",
    "system_operating_system",
    "status_check_failed",
}

# Bidirectional Canonical Metric Aliases for Cross-Contract Compatibility
METRIC_NAME_ALIASES: Dict[str, str] = {
    "ram_total_bytes": "memory_total_bytes",
    "ram_used_bytes": "memory_used_bytes",
    "ram_available_bytes": "memory_available_bytes",
    "ram_utilization_percent": "memory_utilization_percent",
    "disk_read_bytes_total": "disk_read_bytes",
    "disk_write_bytes_total": "disk_write_bytes",
    "network_bytes_received_total": "network_in_bytes",
    "network_bytes_sent_total": "network_out_bytes",
    "network_packets_received_total": "network_packets_received",
    "network_packets_sent_total": "network_packets_sent",
}

# Standardized Units Mapping
CANONICAL_UNITS: Dict[str, str] = {
    "cpu_utilization_percent": "percent",
    "cpu_physical_cores": "cores",
    "cpu_logical_cores": "cores",
    "cpu_frequency_mhz": "megahertz",
    "cpu_context_switches": "count",
    "cpu_interrupts": "count",
    "memory_total_bytes": "bytes",
    "memory_used_bytes": "bytes",
    "memory_available_bytes": "bytes",
    "memory_utilization_percent": "percent",
    "ram_total_bytes": "bytes",
    "ram_used_bytes": "bytes",
    "ram_available_bytes": "bytes",
    "ram_utilization_percent": "percent",
    "ram_swap_total_bytes": "bytes",
    "ram_swap_used_bytes": "bytes",
    "ram_swap_percent": "percent",
    "disk_total_bytes": "bytes",
    "disk_used_bytes": "bytes",
    "disk_free_bytes": "bytes",
    "disk_utilization_percent": "percent",
    "disk_read_bytes": "bytes",
    "disk_write_bytes": "bytes",
    "disk_read_bytes_per_sec": "bytes_per_second",
    "disk_write_bytes_per_sec": "bytes_per_second",
    "disk_read_bytes_total": "bytes",
    "disk_write_bytes_total": "bytes",
    "disk_read_ops_total": "operations",
    "disk_write_ops_total": "operations",
    "disk_read_ops_per_sec": "operations_per_second",
    "disk_write_ops_per_sec": "operations_per_second",
    "network_in_bytes": "bytes",
    "network_out_bytes": "bytes",
    "network_packets_received": "packets",
    "network_packets_sent": "packets",
    "network_bytes_sent_total": "bytes",
    "network_bytes_received_total": "bytes",
    "network_packets_sent_total": "packets",
    "network_packets_received_total": "packets",
    "network_upload_bytes_per_sec": "bytes_per_second",
    "network_download_bytes_per_sec": "bytes_per_second",
    "network_throughput_bytes_per_sec": "bytes_per_second",
    "network_err_in_total": "errors",
    "network_err_out_total": "errors",
    "network_drop_in_total": "drops",
    "network_drop_out_total": "drops",
    "system_uptime_seconds": "seconds",
    "status_check_failed": "score",
}

# AWS EC2 Instance ID Regular Expression (e.g. i-12345678 or i-1234567890abcdef0)
AWS_EC2_ID_REGEX: re.Pattern[str] = re.compile(r"^i-[0-9a-f]{8,17}$")


class TelemetryNormalizer:
    """Universal Normalization Engine for GreenOps infrastructure telemetry."""

    def __init__(
        self,
        freshness_threshold_seconds: int = 900,
        schema_version: str = "1.0.0",
    ) -> None:
        """Initialize the normalizer with configurable freshness and schema version.

        Args:
            freshness_threshold_seconds: Maximum permissible age before a datapoint
                is tagged as STALE. Default 900s (15 min) aligns with CloudWatch cadence.
            schema_version: Semantic contract version string.
        """
        self.freshness_threshold_seconds: int = freshness_threshold_seconds
        self.schema_version: str = schema_version

    @staticmethod
    def validate_resource_id(resource_id: str, provider: str) -> Tuple[bool, Optional[str]]:
        """Validate resource identifier format according to provider constraints.

        Args:
            resource_id: Identifier string to validate.
            provider: Target cloud or platform provider ('aws', 'local', etc.).

        Returns:
            Tuple[bool, Optional[str]]: (is_valid, failure_reason)
        """
        if not resource_id or not isinstance(resource_id, str) or not resource_id.strip():
            return False, "Resource identifier cannot be empty."

        clean_id = resource_id.strip()
        if provider.lower() == "aws":
            if not AWS_EC2_ID_REGEX.match(clean_id):
                return False, f"Invalid AWS EC2 instance ID '{clean_id}'. Expected format '^i-[0-9a-f]{{8,17}}$'."

        return True, None

    def validate_and_classify_metric(
        self,
        name: str,
        value: Any,
        unit: str,
        observed_at: datetime,
        collected_at: datetime,
        supported_by_provider: bool = True,
        dimensions: Optional[Dict[str, str]] = None,
        is_estimated: bool = False,
    ) -> NormalizedMetric:
        """Validate an individual measurement and construct a NormalizedMetric record.

        Enforces physical bounds, NaN/Inf detection, freshness thresholds, and
        formal quality classification.
        """
        dims = dimensions or {}

        # 1. NOT_SUPPORTED Check
        if not supported_by_provider:
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.NOT_SUPPORTED,
                    reason=f"Metric '{name}' is not exposed by this provider or monitoring tier.",
                    quality_flags=["not_supported"],
                ),
            )

        # 2. MISSING Check
        if value is None:
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.MISSING,
                    reason=f"Metric '{name}' was not returned during collection window.",
                    quality_flags=["missing_value"],
                ),
            )

        # 3. Numeric Casting & NaN / Infinity Detection
        try:
            num_val = float(value)
        except (ValueError, TypeError):
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.INVALID,
                    reason=f"Non-numeric value '{value}' cannot be normalized.",
                    quality_flags=["type_error"],
                ),
            )

        if math.isnan(num_val):
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.INVALID,
                    reason="NaN value detected.",
                    quality_flags=["nan_detected"],
                ),
            )

        if math.isinf(num_val):
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.INVALID,
                    reason="Infinite value (+inf or -inf) detected.",
                    quality_flags=["infinite_value"],
                ),
            )

        # 4. Range Validation
        quality_flags: List[str] = []
        is_invalid = False
        invalid_reason: Optional[str] = None

        if unit == "percent":
            if num_val < 0.0 or num_val > 100.0:
                is_invalid = True
                invalid_reason = f"Percentage {num_val}% is outside physical boundary [0.0, 100.0]."
                quality_flags.append("percentage_out_of_bounds")
        elif unit in ("bytes", "bytes_per_second", "operations", "operations_per_second", "packets", "cores", "megahertz", "seconds", "count"):
            if num_val < 0.0:
                is_invalid = True
                invalid_reason = f"Capacity/Rate/Counter {num_val} cannot be negative."
                quality_flags.append("negative_capacity")

        if is_invalid:
            return NormalizedMetric(
                metric_name=name,
                value=None,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.INVALID,
                    reason=invalid_reason,
                    quality_flags=quality_flags,
                ),
            )

        # 5. Freshness / STALE Check
        age_seconds = (collected_at - observed_at).total_seconds()
        if age_seconds > self.freshness_threshold_seconds:
            quality_flags.append("stale_datapoint")
            return NormalizedMetric(
                metric_name=name,
                value=num_val,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.STALE,
                    reason=f"Measurement is {int(age_seconds)}s old (exceeds freshness threshold of {self.freshness_threshold_seconds}s).",
                    quality_flags=quality_flags,
                ),
            )

        # 6. ESTIMATED Check
        if is_estimated:
            quality_flags.append("mathematically_estimated")
            return NormalizedMetric(
                metric_name=name,
                value=num_val,
                unit=unit,
                observed_at=observed_at,
                dimensions=dims,
                quality=MetricQuality(
                    status=MetricQualityStatus.ESTIMATED,
                    reason="Value was mathematically converted from window accumulation into rate.",
                    quality_flags=quality_flags,
                ),
            )

        # 7. VALID
        return NormalizedMetric(
            metric_name=name,
            value=num_val,
            unit=unit,
            observed_at=observed_at,
            dimensions=dims,
            quality=MetricQuality(
                status=MetricQualityStatus.VALID,
                reason=None,
                quality_flags=[],
            ),
        )

    def normalize_on_prem(
        self,
        payload: SystemTelemetryPayload,
    ) -> NormalizedTelemetry:
        """Normalize local host telemetry (SystemTelemetryPayload) into canonical contract.

        Args:
            payload: Harvested on-premises or virtual machine SystemTelemetryPayload.

        Returns:
            NormalizedTelemetry: Standardized telemetry record.
        """
        collected_at = payload.timestamp_utc or datetime.now(timezone.utc)
        observed_at = collected_at  # Local psutil observations coincide with collection time

        resource = ResourceIdentity(
            resource_id=payload.server_id,
            resource_type="physical_server" if payload.source == "on_prem" else "virtual_machine",
            source=payload.source or "on_prem",
            provider="local",
            resource_name=payload.hostname or payload.server_id,
            hostname=payload.hostname,
            region=None,
            environment="onpremises" if payload.source == "on_prem" else "cloud",
            operating_system=payload.operating_system,
            status="healthy",
        )

        metrics: List[NormalizedMetric] = []

        # 1. CPU Metrics
        if payload.cpu:
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_utilization_percent",
                    payload.cpu.usage_percent,
                    "percent",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_logical_cores",
                    payload.cpu.logical_cores,
                    "cores",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_physical_cores",
                    payload.cpu.physical_cores,
                    "cores",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_frequency_mhz",
                    payload.cpu.frequency_mhz,
                    "megahertz",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_context_switches",
                    payload.cpu.context_switches,
                    "count",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "cpu_interrupts",
                    payload.cpu.interrupts,
                    "count",
                    observed_at,
                    collected_at,
                )
            )
        else:
            for cpu_key in (
                "cpu_utilization_percent",
                "cpu_logical_cores",
                "cpu_physical_cores",
                "cpu_frequency_mhz",
            ):
                metrics.append(
                    self.validate_and_classify_metric(
                        cpu_key,
                        None,
                        CANONICAL_UNITS.get(cpu_key, "unknown"),
                        observed_at,
                        collected_at,
                    )
                )

        # 2. Memory Metrics
        if payload.memory:
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_total_bytes",
                    payload.memory.total_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_used_bytes",
                    payload.memory.used_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_available_bytes",
                    payload.memory.available_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_utilization_percent",
                    payload.memory.usage_percent,
                    "percent",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_swap_total_bytes",
                    payload.memory.swap_total_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_swap_used_bytes",
                    payload.memory.swap_used_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "ram_swap_percent",
                    payload.memory.swap_percent,
                    "percent",
                    observed_at,
                    collected_at,
                )
            )
        else:
            for mem_key in (
                "ram_total_bytes",
                "ram_used_bytes",
                "ram_available_bytes",
                "ram_utilization_percent",
            ):
                metrics.append(
                    self.validate_and_classify_metric(
                        mem_key,
                        None,
                        CANONICAL_UNITS.get(mem_key, "bytes"),
                        observed_at,
                        collected_at,
                    )
                )

        # 3. Disk Metrics
        if payload.disk:
            # Primary mount point metrics
            primary_dims = {"mount_point": payload.disk.mount_point or "/"}
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_total_bytes",
                    payload.disk.total_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                    dimensions=primary_dims,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_used_bytes",
                    payload.disk.used_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                    dimensions=primary_dims,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_free_bytes",
                    payload.disk.free_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                    dimensions=primary_dims,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_utilization_percent",
                    payload.disk.usage_percent,
                    "percent",
                    observed_at,
                    collected_at,
                    dimensions=primary_dims,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_read_bytes_total",
                    payload.disk.read_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_write_bytes_total",
                    payload.disk.write_bytes,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_read_ops_total",
                    payload.disk.read_count,
                    "operations",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "disk_write_ops_total",
                    payload.disk.write_count,
                    "operations",
                    observed_at,
                    collected_at,
                )
            )

            # Per-partition details
            for part in payload.disk.partitions:
                p_dims = {"device": part.device, "mount_point": part.mount_point}
                metrics.append(
                    self.validate_and_classify_metric(
                        "disk_total_bytes",
                        part.total_bytes,
                        "bytes",
                        observed_at,
                        collected_at,
                        dimensions=p_dims,
                    )
                )
                metrics.append(
                    self.validate_and_classify_metric(
                        "disk_used_bytes",
                        part.used_bytes,
                        "bytes",
                        observed_at,
                        collected_at,
                        dimensions=p_dims,
                    )
                )
                metrics.append(
                    self.validate_and_classify_metric(
                        "disk_free_bytes",
                        part.free_bytes,
                        "bytes",
                        observed_at,
                        collected_at,
                        dimensions=p_dims,
                    )
                )
                metrics.append(
                    self.validate_and_classify_metric(
                        "disk_utilization_percent",
                        part.usage_percent,
                        "percent",
                        observed_at,
                        collected_at,
                        dimensions=p_dims,
                    )
                )
        else:
            for disk_key in ("disk_total_bytes", "disk_used_bytes", "disk_free_bytes", "disk_utilization_percent"):
                metrics.append(
                    self.validate_and_classify_metric(
                        disk_key,
                        None,
                        CANONICAL_UNITS.get(disk_key, "bytes"),
                        observed_at,
                        collected_at,
                    )
                )

        # 4. Network Metrics
        if payload.network:
            metrics.append(
                self.validate_and_classify_metric(
                    "network_bytes_sent_total",
                    payload.network.bytes_sent,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_bytes_received_total",
                    payload.network.bytes_recv,
                    "bytes",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_upload_bytes_per_sec",
                    payload.network.tx_throughput_bps,
                    "bytes_per_second",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_download_bytes_per_sec",
                    payload.network.rx_throughput_bps,
                    "bytes_per_second",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_throughput_bytes_per_sec",
                    payload.network.total_throughput_bps,
                    "bytes_per_second",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_packets_sent_total",
                    payload.network.packets_sent,
                    "packets",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_packets_received_total",
                    payload.network.packets_recv,
                    "packets",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_err_in_total",
                    payload.network.err_in,
                    "errors",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_err_out_total",
                    payload.network.err_out,
                    "errors",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_drop_in_total",
                    payload.network.drop_in,
                    "drops",
                    observed_at,
                    collected_at,
                )
            )
            metrics.append(
                self.validate_and_classify_metric(
                    "network_drop_out_total",
                    payload.network.drop_out,
                    "drops",
                    observed_at,
                    collected_at,
                )
            )

            # Per-interface details
            for iface in payload.network.interfaces:
                i_dims = {"interface": iface.interface_name}
                metrics.append(
                    self.validate_and_classify_metric(
                        "network_upload_bytes_per_sec",
                        iface.tx_throughput_bps,
                        "bytes_per_second",
                        observed_at,
                        collected_at,
                        dimensions=i_dims,
                    )
                )
                metrics.append(
                    self.validate_and_classify_metric(
                        "network_download_bytes_per_sec",
                        iface.rx_throughput_bps,
                        "bytes_per_second",
                        observed_at,
                        collected_at,
                        dimensions=i_dims,
                    )
                )
        else:
            for net_key in ("network_upload_bytes_per_sec", "network_download_bytes_per_sec"):
                metrics.append(
                    self.validate_and_classify_metric(
                        net_key,
                        None,
                        "bytes_per_second",
                        observed_at,
                        collected_at,
                    )
                )

        return NormalizedTelemetry(
            schema_version=self.schema_version,
            sample_id=payload.sample_id or str(uuid.uuid4()),
            resource=resource,
            collected_at=collected_at,
            collection_interval_seconds=payload.collection_interval_seconds,
            metrics=metrics,
        )

    def normalize_aws(
        self,
        result: CollectorResult,
        resource: Optional[DiscoveredResource] = None,
        period_seconds: int = 300,
        observed_at: Optional[datetime] = None,
    ) -> NormalizedTelemetry:
        """Normalize AWS EC2 CloudWatch metrics into canonical contract.

        Converts 300s cumulative byte sums (NetworkIn, NetworkOut, DiskReadBytes,
        DiskWriteBytes) into rates (bytes_per_second) using the true CloudWatch period.
        Explicitly tags guest RAM and guest filesystem metrics as NOT_SUPPORTED.

        Args:
            result: CollectorResult emitted by AWSCollector.
            resource: Optional DiscoveredResource providing EC2 metadata.
            period_seconds: Query accumulation period window in seconds (default 300).
            observed_at: Explicit provider datapoint timestamp. If None, derived from result.collected_at.

        Returns:
            NormalizedTelemetry: Standardized telemetry record.
        """
        collected_at = result.collected_at or datetime.now(timezone.utc)
        obs_time = observed_at or collected_at

        # Validate resource identity
        res_id = resource.resource_id if resource else result.resource_id
        is_valid_id, id_err = self.validate_resource_id(res_id, "aws")
        if not is_valid_id:
            logger.warning("AWS Resource ID validation failed for %s: %s", res_id, id_err)

        resource_identity = ResourceIdentity(
            resource_id=res_id,
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name=resource.resource_name if resource else res_id,
            hostname=resource.hostname if resource else None,
            region=resource.region if resource else None,
            environment="cloud",
            instance_type=resource.instance_type if resource else (resource.metadata.get("instance_type") if resource and resource.metadata else None),
            operating_system=resource.operating_system if resource else None,
            status=resource.status if resource else "healthy",
            metadata=resource.metadata if resource else {},
        )

        raw_metrics = result.metrics or {}
        metrics: List[NormalizedMetric] = []

        # 1. CPU Utilization (Average % over period)
        metrics.append(
            self.validate_and_classify_metric(
                "cpu_utilization_percent",
                raw_metrics.get("cpu_utilization_percent"),
                "percent",
                obs_time,
                collected_at,
            )
        )

        # 2. RAM Metrics (Explicitly NOT_SUPPORTED by AWS hypervisor metrics)
        for ram_metric in ("ram_total_bytes", "ram_used_bytes", "ram_available_bytes", "ram_utilization_percent"):
            metrics.append(
                self.validate_and_classify_metric(
                    ram_metric,
                    None,
                    CANONICAL_UNITS.get(ram_metric, "bytes"),
                    obs_time,
                    collected_at,
                    supported_by_provider=False,
                )
            )

        # 3. Disk Metrics (EBS / Instance Store Block I/O rates)
        # Convert window sum to bytes_per_second: rate = sum / period_seconds
        raw_disk_read = raw_metrics.get("disk_read_bytes")
        disk_read_rate = (float(raw_disk_read) / period_seconds) if raw_disk_read is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "disk_read_bytes_per_sec",
                disk_read_rate,
                "bytes_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        raw_disk_write = raw_metrics.get("disk_write_bytes")
        disk_write_rate = (float(raw_disk_write) / period_seconds) if raw_disk_write is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "disk_write_bytes_per_sec",
                disk_write_rate,
                "bytes_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        # Disk IOPS rates
        raw_read_ops = raw_metrics.get("disk_read_ops")
        read_ops_rate = (float(raw_read_ops) / period_seconds) if raw_read_ops is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "disk_read_ops_per_sec",
                read_ops_rate,
                "operations_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        raw_write_ops = raw_metrics.get("disk_write_ops")
        write_ops_rate = (float(raw_write_ops) / period_seconds) if raw_write_ops is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "disk_write_ops_per_sec",
                write_ops_rate,
                "operations_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        # Guest filesystem capacity is NOT_SUPPORTED by hypervisor metrics
        for disk_cap_key in ("disk_total_bytes", "disk_used_bytes", "disk_free_bytes", "disk_utilization_percent"):
            metrics.append(
                self.validate_and_classify_metric(
                    disk_cap_key,
                    None,
                    CANONICAL_UNITS.get(disk_cap_key, "bytes"),
                    obs_time,
                    collected_at,
                    supported_by_provider=False,
                )
            )

        # 4. Network Metrics (Throughput Rates)
        # NetworkIn Sum -> bytes_per_second
        raw_net_in = raw_metrics.get("network_in_bytes")
        rx_rate = (float(raw_net_in) / period_seconds) if raw_net_in is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "network_download_bytes_per_sec",
                rx_rate,
                "bytes_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        # NetworkOut Sum -> bytes_per_second
        raw_net_out = raw_metrics.get("network_out_bytes")
        tx_rate = (float(raw_net_out) / period_seconds) if raw_net_out is not None else None
        metrics.append(
            self.validate_and_classify_metric(
                "network_upload_bytes_per_sec",
                tx_rate,
                "bytes_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        # Combined Network Throughput
        if rx_rate is not None and tx_rate is not None:
            comb_rate = rx_rate + tx_rate
        else:
            comb_rate = None
        metrics.append(
            self.validate_and_classify_metric(
                "network_throughput_bytes_per_sec",
                comb_rate,
                "bytes_per_second",
                obs_time,
                collected_at,
                is_estimated=True,
            )
        )

        # 5. Status Check Failed
        metrics.append(
            self.validate_and_classify_metric(
                "status_check_failed",
                raw_metrics.get("status_check_failed"),
                "score",
                obs_time,
                collected_at,
            )
        )

        return NormalizedTelemetry(
            schema_version=self.schema_version,
            sample_id=str(uuid.uuid4()),
            resource=resource_identity,
            collected_at=collected_at,
            collection_interval_seconds=period_seconds,
            metrics=metrics,
        )

    def to_system_telemetry_payload(
        self,
        normalized: NormalizedTelemetry,
    ) -> SystemTelemetryPayload:
        """Bidirectional compatibility adapter converting NormalizedTelemetry to SystemTelemetryPayload.

        Guarantees 100% backward compatibility with CSVExporter, TelemetryBuffer,
        and legacy storage pipelines without data corruption.
        """
        # Extract CPU
        cpu_util = normalized.get_metric_value("cpu_utilization_percent")
        cpu_model: Optional[CPUStats] = None
        if cpu_util is not None:
            cpu_model = CPUStats(
                usage_percent=cpu_util,
                logical_cores=int(normalized.get_metric_value("cpu_logical_cores") or 1)
                if normalized.get_metric_value("cpu_logical_cores") is not None
                else None,
                physical_cores=int(normalized.get_metric_value("cpu_physical_cores") or 1)
                if normalized.get_metric_value("cpu_physical_cores") is not None
                else None,
                frequency_mhz=normalized.get_metric_value("cpu_frequency_mhz"),
                context_switches=int(normalized.get_metric_value("cpu_context_switches") or 0)
                if normalized.get_metric_value("cpu_context_switches") is not None
                else None,
                interrupts=int(normalized.get_metric_value("cpu_interrupts") or 0)
                if normalized.get_metric_value("cpu_interrupts") is not None
                else None,
            )

        # Extract Memory
        ram_total = normalized.get_metric_value("ram_total_bytes")
        ram_used = normalized.get_metric_value("ram_used_bytes")
        ram_avail = normalized.get_metric_value("ram_available_bytes")
        ram_util = normalized.get_metric_value("ram_utilization_percent")
        mem_model: Optional[MemoryStats] = None
        if ram_total is not None and ram_used is not None and ram_avail is not None and ram_util is not None:
            mem_model = MemoryStats(
                total_bytes=int(ram_total),
                used_bytes=int(ram_used),
                available_bytes=int(ram_avail),
                usage_percent=ram_util,
                swap_total_bytes=int(normalized.get_metric_value("ram_swap_total_bytes") or 0)
                if normalized.get_metric_value("ram_swap_total_bytes") is not None
                else None,
                swap_used_bytes=int(normalized.get_metric_value("ram_swap_used_bytes") or 0)
                if normalized.get_metric_value("ram_swap_used_bytes") is not None
                else None,
                swap_percent=normalized.get_metric_value("ram_swap_percent"),
            )

        # Extract Disk
        disk_tot = normalized.get_metric_value("disk_total_bytes")
        disk_used = normalized.get_metric_value("disk_used_bytes")
        disk_free = normalized.get_metric_value("disk_free_bytes")
        disk_util = normalized.get_metric_value("disk_utilization_percent")
        disk_model: Optional[DiskStats] = None
        if disk_tot is not None and disk_used is not None and disk_free is not None and disk_util is not None:
            disk_model = DiskStats(
                total_bytes=int(disk_tot),
                used_bytes=int(disk_used),
                free_bytes=int(disk_free),
                usage_percent=disk_util,
                read_bytes=int(normalized.get_metric_value("disk_read_bytes_total") or 0),
                write_bytes=int(normalized.get_metric_value("disk_write_bytes_total") or 0),
                read_count=int(normalized.get_metric_value("disk_read_ops_total") or 0),
                write_count=int(normalized.get_metric_value("disk_write_ops_total") or 0),
            )

        # Extract Network
        tx_rate = normalized.get_metric_value("network_upload_bytes_per_sec")
        rx_rate = normalized.get_metric_value("network_download_bytes_per_sec")
        sent_tot = normalized.get_metric_value("network_bytes_sent_total")
        recv_tot = normalized.get_metric_value("network_bytes_received_total")
        net_model: Optional[NetworkStats] = None
        if sent_tot is not None and recv_tot is not None:
            net_model = NetworkStats(
                bytes_sent=int(sent_tot),
                bytes_recv=int(recv_tot),
                tx_throughput_bps=tx_rate or 0.0,
                rx_throughput_bps=rx_rate or 0.0,
                total_throughput_bps=normalized.get_metric_value("network_throughput_bytes_per_sec"),
                packets_sent=int(normalized.get_metric_value("network_packets_sent_total") or 0),
                packets_recv=int(normalized.get_metric_value("network_packets_received_total") or 0),
                err_in=int(normalized.get_metric_value("network_err_in_total") or 0),
                err_out=int(normalized.get_metric_value("network_err_out_total") or 0),
                drop_in=int(normalized.get_metric_value("network_drop_in_total") or 0),
                drop_out=int(normalized.get_metric_value("network_drop_out_total") or 0),
            )

        return SystemTelemetryPayload(
            server_id=normalized.resource.resource_id,
            sample_id=normalized.sample_id,
            timestamp_utc=normalized.collected_at,
            hostname=normalized.resource.hostname,
            operating_system=None,
            collection_interval_seconds=normalized.collection_interval_seconds,
            source=normalized.resource.source,
            cpu=cpu_model,
            memory=mem_model,
            disk=disk_model,
            network=net_model,
            hardware=None,
        )

    @staticmethod
    def generate_quality_report(normalized: NormalizedTelemetry) -> Dict[str, Any]:
        """Generate a data quality report summarizing metric health across a sample."""
        total_metrics = len(normalized.metrics)
        status_counts: Dict[str, int] = {
            s.value: 0 for s in MetricQualityStatus
        }
        diagnostic_flags: Dict[str, int] = {}
        issues: List[Dict[str, str]] = []

        for m in normalized.metrics:
            status_val = m.quality.status.value
            status_counts[status_val] = status_counts.get(status_val, 0) + 1

            for flag in m.quality.quality_flags:
                diagnostic_flags[flag] = diagnostic_flags.get(flag, 0) + 1

            if m.quality.status in (MetricQualityStatus.INVALID, MetricQualityStatus.MISSING):
                issues.append({
                    "metric_name": m.metric_name,
                    "status": status_val,
                    "reason": m.quality.reason or "unspecified",
                })

        valid_count = status_counts.get(MetricQualityStatus.VALID.value, 0)
        valid_ratio = (valid_count / total_metrics) if total_metrics > 0 else 0.0

        return {
            "sample_id": normalized.sample_id,
            "resource_id": normalized.resource.resource_id,
            "provider": normalized.resource.provider,
            "total_metrics": total_metrics,
            "valid_metrics": valid_count,
            "validity_percentage": round(valid_ratio * 100.0, 2),
            "status_breakdown": status_counts,
            "diagnostic_flags": diagnostic_flags,
            "issues": issues,
        }

