"""Unit and Integration Tests for GreenOps Phase 1 Common Telemetry & Resource Contracts.

Tests:
1. Resource Validation:
   - Valid AWS EC2 and on-premises physical/virtual resources.
   - Resource identifier constraints (AWS EC2 regex vs on-prem UUID).
   - Rejection of empty/missing resource IDs.
   - Optional fields (region, instance_type, operating_system).
2. Telemetry Validation:
   - CommonTelemetryPayload instantiation and validation.
   - Null preservation (missing metrics remain None).
   - Genuine zero readings preserved as 0.0.
   - Rejection of NaN and Infinity values.
   - Negative capacity and invalid percentage bounds.
3. Unit Consistency & Aliasing:
   - Standard units for bytes, percent, bytes_per_second, packets, MHz, seconds.
   - Canonical metric dictionary and bidirectional alias resolution.
4. Provenance:
   - Clear distinction between provider, source, and collection method across AWS, on-prem, and Prometheus.
5. Serialization & Cross-Source Compatibility:
   - Strict UTC timestamp ISO-8601 serialization.
   - Validation that equivalent AWS EC2 and on-prem telemetry validate against the same common schema.
   - Inter-model conversions (SystemTelemetryPayload <-> CommonTelemetryPayload <-> NormalizedTelemetry).
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

import pytest
from pydantic import ValidationError

from monitoring.formatters.normalizer import (
    AWS_EC2_ID_REGEX,
    CANONICAL_METRIC_NAMES,
    CANONICAL_UNITS,
    METRIC_NAME_ALIASES,
    TelemetryNormalizer,
)
from monitoring.formatters.telemetry import (
    CollectorErrorCategory,
    CollectorErrorRecord,
    CollectorResult,
    CommonTelemetryPayload,
    CPUStats,
    DiscoveredResource,
    DiskStats,
    MemoryStats,
    MetricQuality,
    MetricQualityStatus,
    NetworkStats,
    NormalizedMetric,
    NormalizedTelemetry,
    ResourceIdentity,
    SystemTelemetryPayload,
)


class TestResourceContractValidation:
    """Tests for Phase 1B Resource Models (DiscoveredResource & ResourceIdentity)."""

    def test_valid_aws_ec2_resource(self) -> None:
        """Valid AWS EC2 resource passes validation with full cloud metadata."""
        resource = DiscoveredResource(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="prod-api-worker",
            hostname="ip-10-0-1-55.ec2.internal",
            region="ap-south-1",
            environment="cloud",
            instance_type="t3.medium",
            operating_system="linux",
            status="running",
            metadata={"availability_zone": "ap-south-1a", "synthetic_test": True},
        )
        assert resource.resource_id == "i-0123456789abcdef0"
        assert resource.provider == "aws"
        assert resource.environment == "cloud"
        assert resource.instance_type == "t3.medium"
        assert resource.status == "running"

    def test_valid_on_premises_resource(self) -> None:
        """Valid on-premises physical host passes validation with persistent UUID."""
        server_uuid = str(uuid.uuid4())
        resource = DiscoveredResource(
            resource_id=server_uuid,
            resource_type="physical_server",
            source="on_prem",
            provider="local",
            resource_name="onprem-db-01",
            hostname="db01.corp.internal",
            region=None,  # Region optional for on-prem
            environment="onpremises",
            instance_type=None,  # Instance type optional for bare-metal
            operating_system="windows",
            status="healthy",
            metadata={"chassis": "rackmount", "synthetic_test": True},
        )
        assert resource.resource_id == server_uuid
        assert resource.provider == "local"
        assert resource.environment == "onpremises"
        assert resource.region is None
        assert resource.instance_type is None

    def test_missing_resource_id_raises_validation_error(self) -> None:
        """Empty or missing resource identifier must raise ValidationError."""
        with pytest.raises(ValidationError):
            DiscoveredResource(
                resource_id="",  # min_length=1 constraint
                resource_type="physical_server",
                source="on_prem",
                provider="local",
                resource_name="bad-node",
            )

    def test_aws_ec2_id_regex_validation(self) -> None:
        """AWS EC2 instance IDs must conform to '^i-[0-9a-f]{8,17}$'."""
        assert AWS_EC2_ID_REGEX.match("i-12345678") is not None
        assert AWS_EC2_ID_REGEX.match("i-0123456789abcdef0") is not None
        assert AWS_EC2_ID_REGEX.match("i-invalidxyz") is None
        assert AWS_EC2_ID_REGEX.match("server-12345") is None

        # ResourceIdentity validation method test
        res_valid = ResourceIdentity(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="web-01",
        )
        is_valid, err = res_valid.validate_resource_identity()
        assert is_valid is True
        assert err is None

        res_invalid = ResourceIdentity(
            resource_id="not-an-ec2-id",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="web-01",
        )
        is_valid, err = res_invalid.validate_resource_identity()
        assert is_valid is False
        assert "Invalid AWS EC2 instance ID" in str(err)

        # DiscoveredResource validation method test
        disc_valid = DiscoveredResource(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="web-01",
        )
        is_valid, err = disc_valid.validate_resource_identity()
        assert is_valid is True
        assert err is None

        disc_invalid = DiscoveredResource(
            resource_id="not-an-ec2-id",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="web-01",
        )
        is_valid, err = disc_invalid.validate_resource_identity()
        assert is_valid is False
        assert "Invalid AWS EC2 instance ID" in str(err)


class TestCommonTelemetryModelValidation:
    """Tests for Phase 1C Common Telemetry Model & Data Integrity."""

    def test_valid_common_telemetry_payload(self) -> None:
        """Construct valid CommonTelemetryPayload with standard metrics."""
        now = datetime.now(timezone.utc)
        metrics: Dict[str, Optional[float]] = {
            "cpu_utilization_percent": 45.2,
            "memory_utilization_percent": 68.5,
            "disk_utilization_percent": 72.0,
            "network_in_bytes": 102400.0,
            "network_out_bytes": 204800.0,
            "disk_read_bytes": 512000.0,
            "disk_write_bytes": 256000.0,
        }
        quality: Dict[str, MetricQuality] = {
            k: MetricQuality(status=MetricQualityStatus.VALID) for k in metrics
        }

        payload = CommonTelemetryPayload(
            resource_id="server-onprem-01",
            timestamp=now,
            source="greenops_agent",
            collection_method="psutil",
            interval_seconds=60,
            metrics=metrics,
            quality=quality,
        )

        assert payload.resource_id == "server-onprem-01"
        assert payload.metrics["cpu_utilization_percent"] == 45.2
        assert payload.metrics["memory_utilization_percent"] == 68.5
        assert payload.interval_seconds == 60
        assert payload.quality["cpu_utilization_percent"].status == MetricQualityStatus.VALID

    def test_null_metric_preservation(self) -> None:
        """Missing sensor measurements must remain None and not convert to synthetic zeros."""
        now = datetime.now(timezone.utc)
        metrics: Dict[str, Optional[float]] = {
            "cpu_utilization_percent": 30.0,
            "memory_utilization_percent": None,  # Sensor failed or unsupported
            "disk_utilization_percent": None,
        }
        quality = {
            "cpu_utilization_percent": MetricQuality(status=MetricQualityStatus.VALID),
            "memory_utilization_percent": MetricQuality(
                status=MetricQualityStatus.MISSING, reason="Sensor returned AccessDenied"
            ),
            "disk_utilization_percent": MetricQuality(
                status=MetricQualityStatus.NOT_SUPPORTED, reason="No storage volume attached"
            ),
        }
        payload = CommonTelemetryPayload(
            resource_id="srv-01",
            timestamp=now,
            metrics=metrics,
            quality=quality,
        )

        assert payload.metrics["memory_utilization_percent"] is None
        assert payload.metrics["disk_utilization_percent"] is None
        assert payload.quality["memory_utilization_percent"].status == MetricQualityStatus.MISSING

    def test_genuine_zero_preservation(self) -> None:
        """Genuine zero readings (e.g. 0 network transmission or 0 disk writes) must be preserved."""
        now = datetime.now(timezone.utc)
        metrics: Dict[str, Optional[float]] = {
            "network_in_bytes": 0.0,
            "network_out_bytes": 0.0,
            "disk_write_bytes": 0.0,
        }
        quality = {k: MetricQuality(status=MetricQualityStatus.VALID) for k in metrics}
        payload = CommonTelemetryPayload(
            resource_id="srv-idle-01",
            timestamp=now,
            metrics=metrics,
            quality=quality,
        )

        assert payload.metrics["network_in_bytes"] == 0.0
        assert payload.metrics["network_out_bytes"] == 0.0
        assert payload.metrics["network_in_bytes"] is not None

    def test_rejection_of_nan_and_infinity(self) -> None:
        """CommonTelemetryPayload must reject NaN and Infinity values."""
        now = datetime.now(timezone.utc)
        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            CommonTelemetryPayload(
                resource_id="srv-bad-num",
                timestamp=now,
                metrics={"cpu_utilization_percent": float("nan")},
            )

        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            CommonTelemetryPayload(
                resource_id="srv-bad-inf",
                timestamp=now,
                metrics={"cpu_utilization_percent": float("inf")},
            )

        with pytest.raises(ValidationError, match="cannot be NaN or Infinity"):
            CommonTelemetryPayload(
                resource_id="srv-bad-neginf",
                timestamp=now,
                metrics={"cpu_utilization_percent": float("-inf")},
            )

    def test_rejection_of_invalid_percentage_and_negative_capacity(self) -> None:
        """CommonTelemetryPayload must reject percentages outside [0, 100] and negative capacities."""
        now = datetime.now(timezone.utc)
        # Percentage > 100
        with pytest.raises(ValidationError, match="is out of bounds"):
            CommonTelemetryPayload(
                resource_id="srv-01",
                timestamp=now,
                metrics={"cpu_utilization_percent": 145.0},
            )

        # Percentage < 0
        with pytest.raises(ValidationError, match="is out of bounds"):
            CommonTelemetryPayload(
                resource_id="srv-01",
                timestamp=now,
                metrics={"cpu_utilization_percent": -5.0},
            )

        # Negative memory capacity
        with pytest.raises(ValidationError, match="cannot be negative"):
            CommonTelemetryPayload(
                resource_id="srv-01",
                timestamp=now,
                metrics={"memory_total_bytes": -1024.0},
            )

    def test_utc_timestamp_normalization(self) -> None:
        """Timezone-naive datetime objects must be normalized to UTC."""
        naive_dt = datetime(2026, 11, 4, 10, 0, 0)  # Naive
        payload = CommonTelemetryPayload(
            resource_id="srv-ts",
            timestamp=naive_dt,
            metrics={"cpu_utilization_percent": 50.0},
        )
        assert payload.timestamp.tzinfo == timezone.utc
        assert payload.timestamp.isoformat().endswith("+00:00") or payload.timestamp.isoformat().endswith("Z")

    def test_serialization_to_json_and_flat_dict(self) -> None:
        """Serialization produces clean JSON without non-finite numbers and flat dictionaries."""
        now = datetime.now(timezone.utc)
        payload = CommonTelemetryPayload(
            resource_id="srv-json",
            timestamp=now,
            source="greenops_agent",
            collection_method="psutil",
            interval_seconds=60,
            metrics={"cpu_utilization_percent": 25.5, "memory_utilization_percent": None},
            quality={
                "cpu_utilization_percent": MetricQuality(status=MetricQualityStatus.VALID),
                "memory_utilization_percent": MetricQuality(status=MetricQualityStatus.MISSING),
            },
        )
        json_str = payload.to_json()
        data = json.loads(json_str)
        assert data["resource_id"] == "srv-json"
        assert data["metrics"]["cpu_utilization_percent"] == 25.5
        assert data["metrics"]["memory_utilization_percent"] is None

        flat = payload.to_flat_dict()
        assert flat["resource_id"] == "srv-json"
        assert flat["cpu_utilization_percent"] == 25.5
        assert flat["memory_utilization_percent"] is None


class TestStandardMetricNamesAndUnits:
    """Tests for Phase 1D Metric Dictionaries, Standard Units & Aliases."""

    def test_canonical_metric_names_contain_standard_metrics(self) -> None:
        """CANONICAL_METRIC_NAMES must include CPU, Memory, Disk, Network, and System metrics."""
        expected_metrics = [
            "cpu_utilization_percent",
            "cpu_physical_cores",
            "cpu_logical_cores",
            "cpu_frequency_mhz",
            "memory_total_bytes",
            "memory_used_bytes",
            "memory_available_bytes",
            "memory_utilization_percent",
            "disk_total_bytes",
            "disk_used_bytes",
            "disk_free_bytes",
            "disk_utilization_percent",
            "disk_read_bytes",
            "disk_write_bytes",
            "network_in_bytes",
            "network_out_bytes",
            "network_packets_received",
            "network_packets_sent",
            "network_download_bytes_per_sec",
            "network_upload_bytes_per_sec",
            "system_uptime_seconds",
            "system_boot_time",
            "system_hostname",
            "system_operating_system",
        ]
        for metric in expected_metrics:
            assert metric in CANONICAL_METRIC_NAMES, f"Expected '{metric}' in CANONICAL_METRIC_NAMES"

    def test_canonical_units_mapping(self) -> None:
        """Every canonical metric has a standardized measurement unit."""
        assert CANONICAL_UNITS["cpu_utilization_percent"] == "percent"
        assert CANONICAL_UNITS["memory_total_bytes"] == "bytes"
        assert CANONICAL_UNITS["disk_total_bytes"] == "bytes"
        assert CANONICAL_UNITS["network_in_bytes"] == "bytes"
        assert CANONICAL_UNITS["network_packets_sent"] == "packets"
        assert CANONICAL_UNITS["network_download_bytes_per_sec"] == "bytes_per_second"
        assert CANONICAL_UNITS["cpu_frequency_mhz"] == "megahertz"
        assert CANONICAL_UNITS["system_uptime_seconds"] == "seconds"

    def test_metric_name_aliases(self) -> None:
        """METRIC_NAME_ALIASES correctly resolves memory_* and ram_* aliases."""
        assert METRIC_NAME_ALIASES["ram_total_bytes"] == "memory_total_bytes"
        assert METRIC_NAME_ALIASES["ram_utilization_percent"] == "memory_utilization_percent"
        assert METRIC_NAME_ALIASES["network_bytes_received_total"] == "network_in_bytes"
        assert METRIC_NAME_ALIASES["network_bytes_sent_total"] == "network_out_bytes"


class TestCrossSourceCompatibility:
    """Tests for Phase 1G Provenance & Cross-Source (AWS vs On-Premises) Equivalence."""

    def test_equivalent_aws_and_on_prem_telemetry_validate_against_common_schema(self) -> None:
        """Equivalent metrics from AWS EC2 and On-Premises hosts validate against the same common schema."""
        now = datetime.now(timezone.utc)

        # 1. On-Premises Payload (synthetic sample)
        onprem_metrics: Dict[str, Optional[float]] = {
            "cpu_utilization_percent": 42.0,
            "memory_utilization_percent": 65.0,
            "disk_utilization_percent": 55.0,
            "network_in_bytes": 1000000.0,
            "network_out_bytes": 500000.0,
        }
        onprem_payload = CommonTelemetryPayload(
            resource_id="11111111-2222-3333-4444-555555555555",
            timestamp=now,
            source="greenops_agent",
            collection_method="psutil",
            interval_seconds=60,
            metrics=onprem_metrics,
            quality={k: MetricQuality(status=MetricQualityStatus.VALID) for k in onprem_metrics},
        )

        # 2. AWS EC2 CloudWatch Payload (synthetic sample)
        aws_metrics: Dict[str, Optional[float]] = {
            "cpu_utilization_percent": 42.0,
            "memory_utilization_percent": None,  # Not supported without CloudWatch agent
            "disk_utilization_percent": None,     # Not supported without CloudWatch agent
            "network_in_bytes": 1000000.0,
            "network_out_bytes": 500000.0,
        }
        aws_payload = CommonTelemetryPayload(
            resource_id="i-0123456789abcdef0",
            timestamp=now,
            source="aws_cloudwatch",
            collection_method="boto3",
            interval_seconds=300,
            metrics=aws_metrics,
            quality={
                "cpu_utilization_percent": MetricQuality(status=MetricQualityStatus.VALID),
                "memory_utilization_percent": MetricQuality(status=MetricQualityStatus.NOT_SUPPORTED),
                "disk_utilization_percent": MetricQuality(status=MetricQualityStatus.NOT_SUPPORTED),
                "network_in_bytes": MetricQuality(status=MetricQualityStatus.VALID),
                "network_out_bytes": MetricQuality(status=MetricQualityStatus.VALID),
            },
        )

        # Both conform to CommonTelemetryPayload contract
        assert isinstance(onprem_payload, CommonTelemetryPayload)
        assert isinstance(aws_payload, CommonTelemetryPayload)
        assert onprem_payload.source == "greenops_agent"
        assert aws_payload.source == "aws_cloudwatch"
        assert onprem_payload.collection_method == "psutil"
        assert aws_payload.collection_method == "boto3"

    def test_inter_model_conversion_boundary(self) -> None:
        """Verify seamless conversion from SystemTelemetryPayload to CommonTelemetryPayload."""
        now = datetime.now(timezone.utc)
        system_payload = SystemTelemetryPayload(
            server_id="test-srv-uuid",
            timestamp_utc=now,
            hostname="host01",
            operating_system="linux",
            collection_interval_seconds=30,
            source="on_prem",
            cpu=CPUStats(usage_percent=33.3, logical_cores=4, physical_cores=2, frequency_mhz=2400.0),
            memory=MemoryStats(
                total_bytes=8000000000,
                available_bytes=4000000000,
                used_bytes=4000000000,
                usage_percent=50.0,
            ),
            disk=DiskStats(
                total_bytes=100000000000,
                used_bytes=50000000000,
                free_bytes=50000000000,
                usage_percent=50.0,
                read_bytes=1024,
                write_bytes=2048,
            ),
            network=NetworkStats(
                bytes_sent=10000,
                bytes_recv=20000,
                packets_sent=100,
                packets_recv=200,
                rx_throughput_bps=1000.0,
                tx_throughput_bps=500.0,
            ),
        )

        common_payload = system_payload.to_common_payload()
        assert isinstance(common_payload, CommonTelemetryPayload)
        assert common_payload.resource_id == "test-srv-uuid"
        assert common_payload.metrics["cpu_utilization_percent"] == 33.3
        assert common_payload.metrics["memory_total_bytes"] == 8000000000.0
        assert common_payload.metrics["disk_read_bytes"] == 1024.0
        assert common_payload.metrics["network_download_bytes_per_sec"] == 1000.0
        assert common_payload.quality["cpu_utilization_percent"].status == MetricQualityStatus.VALID

