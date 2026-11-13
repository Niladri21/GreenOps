"""Unit and Integration Tests for GreenOps Cross-Provider Telemetry Normalization Engine.

Tests:
1. Canonical Contract Schemas (ResourceIdentity, MetricQuality, NormalizedMetric, NormalizedTelemetry).
2. NaN and Infinity Validation Rules.
3. Resource Identifier Format Validation (AWS EC2 regex vs on-prem UUID).
4. On-Premises Telemetry Normalization (SystemTelemetryPayload -> NormalizedTelemetry).
5. AWS CloudWatch Telemetry Normalization (AWSEC2Stats -> NormalizedTelemetry, Rate conversions).
6. Missing and Unsupported Metric Quality Handling (NOT_SUPPORTED vs MISSING vs INVALID).
7. Stale Metric Detection based on Freshness Thresholds.
8. Backward Compatibility Bridge (NormalizedTelemetry -> SystemTelemetryPayload -> CSVExporter).
9. Quality Reporting Utility.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest
from pydantic import ValidationError

from monitoring.formatters.normalizer import (
    AWS_EC2_ID_REGEX,
    CANONICAL_METRIC_NAMES,
    CANONICAL_UNITS,
    TelemetryNormalizer,
)
from monitoring.formatters.telemetry import (
    CollectorResult,
    CPUStats,
    DiscoveredResource,
    DiskPartitionStats,
    DiskStats,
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


class TestCanonicalContractSchemas:
    """Tests for Phase 2 Canonical Telemetry Contract Pydantic models."""

    def test_resource_identity_instantiation(self) -> None:
        """ResourceIdentity requires all mandatory identity attributes."""
        res = ResourceIdentity(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="prod-web-01",
            hostname="ip-10-0-1-50.ec2.internal",
            region="ap-south-1",
        )
        assert res.resource_id == "i-0123456789abcdef0"
        assert res.provider == "aws"
        assert res.region == "ap-south-1"

    def test_metric_quality_status_enum(self) -> None:
        """MetricQualityStatus provides all 6 canonical statuses."""
        assert MetricQualityStatus.VALID == "VALID"
        assert MetricQualityStatus.MISSING == "MISSING"
        assert MetricQualityStatus.INVALID == "INVALID"
        assert MetricQualityStatus.STALE == "STALE"
        assert MetricQualityStatus.ESTIMATED == "ESTIMATED"
        assert MetricQualityStatus.NOT_SUPPORTED == "NOT_SUPPORTED"

    def test_normalized_metric_rejects_nan_and_inf(self) -> None:
        """NormalizedMetric must reject NaN and Infinity in value field."""
        now = datetime.now(timezone.utc)
        quality = MetricQuality(status=MetricQualityStatus.VALID)

        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            NormalizedMetric(
                metric_name="cpu_utilization_percent",
                value=float("nan"),
                unit="percent",
                observed_at=now,
                quality=quality,
            )

        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            NormalizedMetric(
                metric_name="cpu_utilization_percent",
                value=float("inf"),
                unit="percent",
                observed_at=now,
                quality=quality,
            )

        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            NormalizedMetric(
                metric_name="cpu_utilization_percent",
                value=float("-inf"),
                unit="percent",
                observed_at=now,
                quality=quality,
            )

    def test_normalized_telemetry_methods(self) -> None:
        """NormalizedTelemetry helper methods query metrics by name and dimensions."""
        now = datetime.now(timezone.utc)
        res = ResourceIdentity(
            resource_id="server-123",
            resource_type="physical_server",
            source="on_prem",
            provider="local",
            resource_name="node-01",
        )
        metric1 = NormalizedMetric(
            metric_name="cpu_utilization_percent",
            value=45.5,
            unit="percent",
            observed_at=now,
            quality=MetricQuality(status=MetricQualityStatus.VALID),
        )
        metric2 = NormalizedMetric(
            metric_name="disk_utilization_percent",
            value=80.0,
            unit="percent",
            observed_at=now,
            dimensions={"device": "sda1"},
            quality=MetricQuality(status=MetricQualityStatus.VALID),
        )

        payload = NormalizedTelemetry(
            resource=res,
            metrics=[metric1, metric2],
        )

        assert payload.get_metric_value("cpu_utilization_percent") == 45.5
        assert payload.get_metric_value("disk_utilization_percent", {"device": "sda1"}) == 80.0
        assert payload.get_metric_value("non_existent") is None

        # Tabular flat dict contains canonical top-level fields
        flat = payload.to_flat_dict()
        assert flat["resource_id"] == "server-123"
        assert flat["cpu_utilization_percent"] == 45.5
        assert flat["disk_utilization_percent_sda1"] == 80.0


class TestResourceIdentifierValidation:
    """Tests for Phase 7 Resource Identifier Validation."""

    def test_aws_ec2_id_regex(self) -> None:
        """EC2 IDs must match 8-char or 17-char hexadecimal patterns."""
        valid_ids = [
            "i-12345678",
            "i-abcdef12",
            "i-0123456789abcdef0",
            "i-11112222333344445",
        ]
        for v in valid_ids:
            assert AWS_EC2_ID_REGEX.match(v) is not None
            is_valid, err = TelemetryNormalizer.validate_resource_id(v, "aws")
            assert is_valid is True
            assert err is None

        invalid_ids = [
            "12345678",           # missing i-
            "i-xyz",              # non-hex
            "i-123",              # too short (< 8 chars)
            "i-0123456789abcdef01234", # too long (> 17 chars)
            "ip-10-0-0-1",        # hostname passed as ID
            "",                   # empty
        ]
        for inv in invalid_ids:
            is_valid, err = TelemetryNormalizer.validate_resource_id(inv, "aws")
            assert is_valid is False
            assert err is not None

    def test_on_prem_resource_id_validation(self) -> None:
        """On-prem resource IDs accept UUIDs and valid host identifiers."""
        is_valid, err = TelemetryNormalizer.validate_resource_id("e8841021-d70c-48be-85b3-fc29e5e31766", "local")
        assert is_valid is True

        is_valid_empty, err_empty = TelemetryNormalizer.validate_resource_id("   ", "local")
        assert is_valid_empty is False


class TestOnPremTelemetryNormalization:
    """Tests for On-Premises Normalization (SystemTelemetryPayload -> NormalizedTelemetry)."""

    def test_full_on_prem_payload_normalization(self) -> None:
        """A complete on-prem payload maps cleanly to canonical metric names and units."""
        now = datetime.now(timezone.utc)
        payload = SystemTelemetryPayload(
            server_id="srv-prod-01",
            sample_id="samp-001",
            timestamp_utc=now,
            hostname="prod-host",
            operating_system="linux",
            source="on_prem",
            cpu=CPUStats(
                usage_percent=32.4,
                logical_cores=8,
                physical_cores=4,
                frequency_mhz=3600.0,
                context_switches=1000,
                interrupts=500,
            ),
            memory=MemoryStats(
                total_bytes=16000000000,
                used_bytes=8000000000,
                available_bytes=8000000000,
                usage_percent=50.0,
            ),
            disk=DiskStats(
                total_bytes=500000000000,
                used_bytes=200000000000,
                free_bytes=300000000000,
                usage_percent=40.0,
                read_bytes=1024000,
                write_bytes=2048000,
                partitions=[
                    DiskPartitionStats(
                        device="/dev/sda1",
                        mount_point="/",
                        total_bytes=500000000000,
                        used_bytes=200000000000,
                        free_bytes=300000000000,
                        usage_percent=40.0,
                    )
                ],
            ),
            network=NetworkStats(
                bytes_sent=5000000,
                bytes_recv=10000000,
                tx_throughput_bps=50000.0,
                rx_throughput_bps=100000.0,
                total_throughput_bps=150000.0,
            ),
        )

        normalizer = TelemetryNormalizer()
        normalized = normalizer.normalize_on_prem(payload)

        assert normalized.resource.resource_id == "srv-prod-01"
        assert normalized.resource.provider == "local"

        # Check canonical CPU metrics
        cpu_util = normalized.get_metric("cpu_utilization_percent")
        assert cpu_util is not None
        assert cpu_util.value == 32.4
        assert cpu_util.unit == "percent"
        assert cpu_util.quality.status == MetricQualityStatus.VALID

        # Check canonical RAM metrics
        ram_used = normalized.get_metric("ram_used_bytes")
        assert ram_used is not None
        assert ram_used.value == 8000000000.0
        assert ram_used.unit == "bytes"

        # Check partition dimensions
        part_util = normalized.get_metric("disk_utilization_percent", {"device": "/dev/sda1", "mount_point": "/"})
        assert part_util is not None
        assert part_util.value == 40.0

        # Check Network throughput
        tx_metric = normalized.get_metric("network_upload_bytes_per_sec")
        assert tx_metric is not None
        assert tx_metric.value == 50000.0
        assert tx_metric.unit == "bytes_per_second"

    def test_missing_sub_models_handling(self) -> None:
        """When hardware collectors return None, metrics are tagged as MISSING, not fabricated as 0."""
        payload = SystemTelemetryPayload(
            server_id="srv-partial",
            timestamp_utc=datetime.now(timezone.utc),
            cpu=None,
            memory=None,
            disk=None,
            network=None,
        )

        normalizer = TelemetryNormalizer()
        normalized = normalizer.normalize_on_prem(payload)

        cpu_m = normalized.get_metric("cpu_utilization_percent")
        assert cpu_m is not None
        assert cpu_m.value is None
        assert cpu_m.quality.status == MetricQualityStatus.MISSING

        mem_m = normalized.get_metric("ram_total_bytes")
        assert mem_m is not None
        assert mem_m.value is None
        assert mem_m.quality.status == MetricQualityStatus.MISSING

    def test_out_of_bounds_metrics_flagged_invalid(self) -> None:
        """Percentages > 100% or negative counters must be classified as INVALID."""
        normalizer = TelemetryNormalizer()
        now = datetime.now(timezone.utc)

        # Invalid percentage
        m_pct = normalizer.validate_and_classify_metric(
            "cpu_utilization_percent",
            120.0,
            "percent",
            now,
            now,
        )
        assert m_pct.value is None
        assert m_pct.quality.status == MetricQualityStatus.INVALID
        assert "percentage_out_of_bounds" in m_pct.quality.quality_flags

        # Negative capacity
        m_bytes = normalizer.validate_and_classify_metric(
            "ram_used_bytes",
            -500,
            "bytes",
            now,
            now,
        )
        assert m_bytes.value is None
        assert m_bytes.quality.status == MetricQualityStatus.INVALID
        assert "negative_capacity" in m_bytes.quality.quality_flags


class TestAWSCloudWatchNormalization:
    """Tests for AWS CloudWatch Normalization (AWSEC2Stats -> NormalizedTelemetry)."""

    def test_aws_rate_conversion_and_unsupported_ram(self) -> None:
        """CloudWatch 300s byte sums must be converted into rates (B/s), and RAM marked NOT_SUPPORTED."""
        now = datetime.now(timezone.utc)
        obs_time = now - timedelta(seconds=120)

        # Emulated result from AWSCollector for a 300-second window
        result = CollectorResult(
            collector_name="AWSCollector",
            source="cloud",
            provider="aws",
            resource_id="i-0123456789abcdef0",
            collected_at=now,
            status="success",
            metrics={
                "cpu_utilization_percent": 15.5,
                "network_in_bytes": 3000000.0,   # 3 MB in 300s -> 10,000 B/s
                "network_out_bytes": 1500000.0,  # 1.5 MB in 300s -> 5,000 B/s
                "disk_read_bytes": 600000.0,     # 600 KB in 300s -> 2,000 B/s
                "disk_write_bytes": 1200000.0,   # 1.2 MB in 300s -> 4,000 B/s
                "disk_read_ops": 300.0,          # 300 ops in 300s -> 1.0 ops/s
                "disk_write_ops": 600.0,         # 600 ops in 300s -> 2.0 ops/s
                "status_check_failed": 0.0,
            },
        )

        discovered = DiscoveredResource(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="web-cluster-01",
            region="ap-south-1",
        )

        normalizer = TelemetryNormalizer()
        normalized = normalizer.normalize_aws(
            result=result,
            resource=discovered,
            period_seconds=300,
            observed_at=obs_time,
        )

        assert normalized.resource.resource_id == "i-0123456789abcdef0"
        assert normalized.resource.provider == "aws"
        assert normalized.resource.region == "ap-south-1"

        # 1. CPU
        cpu_m = normalized.get_metric("cpu_utilization_percent")
        assert cpu_m is not None
        assert cpu_m.value == 15.5
        assert cpu_m.observed_at == obs_time

        # 2. RAM is NOT_SUPPORTED
        ram_m = normalized.get_metric("ram_total_bytes")
        assert ram_m is not None
        assert ram_m.value is None
        assert ram_m.quality.status == MetricQualityStatus.NOT_SUPPORTED

        # 3. Network Ingress Rate: 3,000,000 / 300 = 10,000 B/s
        rx_rate_m = normalized.get_metric("network_download_bytes_per_sec")
        assert rx_rate_m is not None
        assert rx_rate_m.value == pytest.approx(10000.0)
        assert rx_rate_m.unit == "bytes_per_second"
        assert rx_rate_m.quality.status == MetricQualityStatus.ESTIMATED

        # 4. Network Egress Rate: 1,500,000 / 300 = 5,000 B/s
        tx_rate_m = normalized.get_metric("network_upload_bytes_per_sec")
        assert tx_rate_m is not None
        assert tx_rate_m.value == pytest.approx(5000.0)

        # 5. Combined Throughput: 10,000 + 5,000 = 15,000 B/s
        total_rate_m = normalized.get_metric("network_throughput_bytes_per_sec")
        assert total_rate_m is not None
        assert total_rate_m.value == pytest.approx(15000.0)

        # 6. Disk Read Rate: 600,000 / 300 = 2,000 B/s
        disk_r_m = normalized.get_metric("disk_read_bytes_per_sec")
        assert disk_r_m is not None
        assert disk_r_m.value == pytest.approx(2000.0)

        # 7. Disk IOPS: 300 / 300 = 1.0 ops/s
        disk_iops_m = normalized.get_metric("disk_read_ops_per_sec")
        assert disk_iops_m is not None
        assert disk_iops_m.value == pytest.approx(1.0)


class TestStaleMetricDetection:
    """Tests for Phase 6 & 8 Freshness and STALE metric detection."""

    def test_stale_metric_tagging(self) -> None:
        """Datapoint older than freshness_threshold_seconds must be marked STALE."""
        normalizer = TelemetryNormalizer(freshness_threshold_seconds=600)  # 10 min threshold
        collected_at = datetime.now(timezone.utc)
        observed_at = collected_at - timedelta(seconds=700)  # 11 min 40s ago (stale)

        m = normalizer.validate_and_classify_metric(
            "cpu_utilization_percent",
            40.0,
            "percent",
            observed_at,
            collected_at,
        )

        assert m.value == 40.0  # Value is preserved
        assert m.quality.status == MetricQualityStatus.STALE
        assert "stale_datapoint" in m.quality.quality_flags


class TestBackwardCompatibilityBridge:
    """Tests for Phase 12 Backward Compatibility with SystemTelemetryPayload."""

    def test_bidirectional_roundtrip_conversion(self) -> None:
        """NormalizedTelemetry must convert back to SystemTelemetryPayload cleanly."""
        now = datetime.now(timezone.utc)
        original_payload = SystemTelemetryPayload(
            server_id="host-roundtrip",
            timestamp_utc=now,
            hostname="my-box",
            source="on_prem",
            cpu=CPUStats(usage_percent=55.0, logical_cores=4, physical_cores=2),
            memory=MemoryStats(
                total_bytes=8000000000,
                used_bytes=4000000000,
                available_bytes=4000000000,
                usage_percent=50.0,
            ),
            disk=DiskStats(
                total_bytes=100000000000,
                used_bytes=50000000000,
                free_bytes=50000000000,
                usage_percent=50.0,
            ),
            network=NetworkStats(
                bytes_sent=1000,
                bytes_recv=2000,
                tx_throughput_bps=100.0,
                rx_throughput_bps=200.0,
            ),
        )

        normalizer = TelemetryNormalizer()
        normalized = normalizer.normalize_on_prem(original_payload)

        # Convert back
        restored_payload = normalizer.to_system_telemetry_payload(normalized)

        assert restored_payload.server_id == "host-roundtrip"
        assert restored_payload.hostname == "my-box"
        assert restored_payload.cpu is not None
        assert restored_payload.cpu.usage_percent == 55.0
        assert restored_payload.memory is not None
        assert restored_payload.memory.total_bytes == 8000000000
        assert restored_payload.disk is not None
        assert restored_payload.disk.total_bytes == 100000000000
        assert restored_payload.network is not None
        assert restored_payload.network.bytes_sent == 1000

        # Verify exportable to flat dict with 34 canonical CSV columns
        flat = restored_payload.to_flat_dict()
        assert "cpu_usage_percent" in flat
        assert "memory_total_bytes" in flat
        assert "disk_total_bytes" in flat
        assert "network_bytes_sent" in flat


class TestQualityReporting:
    """Tests for Phase 13 Normalization Quality Reporting."""

    def test_quality_report_generation(self) -> None:
        """Quality report produces accurate counts, percentages, and issue lists."""
        now = datetime.now(timezone.utc)
        res = ResourceIdentity(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="db-prod-01",
        )

        m_valid = NormalizedMetric(
            metric_name="cpu_utilization_percent",
            value=10.0,
            unit="percent",
            observed_at=now,
            quality=MetricQuality(status=MetricQualityStatus.VALID),
        )
        m_missing = NormalizedMetric(
            metric_name="disk_read_bytes_per_sec",
            value=None,
            unit="bytes_per_second",
            observed_at=now,
            quality=MetricQuality(
                status=MetricQualityStatus.MISSING,
                reason="Datapoints list empty",
                quality_flags=["missing_value"],
            ),
        )
        m_not_supported = NormalizedMetric(
            metric_name="ram_total_bytes",
            value=None,
            unit="bytes",
            observed_at=now,
            quality=MetricQuality(
                status=MetricQualityStatus.NOT_SUPPORTED,
                reason="AWS does not expose RAM",
                quality_flags=["not_supported"],
            ),
        )

        payload = NormalizedTelemetry(
            resource=res,
            metrics=[m_valid, m_missing, m_not_supported],
        )

        report = TelemetryNormalizer.generate_quality_report(payload)

        assert report["resource_id"] == "i-0123456789abcdef0"
        assert report["provider"] == "aws"
        assert report["total_metrics"] == 3
        assert report["valid_metrics"] == 1
        assert report["validity_percentage"] == pytest.approx(33.33, abs=0.01)
        assert report["status_breakdown"]["VALID"] == 1
        assert report["status_breakdown"]["MISSING"] == 1
        assert report["status_breakdown"]["NOT_SUPPORTED"] == 1
        assert len(report["issues"]) == 1
        assert report["issues"][0]["metric_name"] == "disk_read_bytes_per_sec"

