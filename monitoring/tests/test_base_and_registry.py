"""Unit tests for GreenOps BaseCollector, AWSCollector, and CollectorRegistry.

Validates the unified collector contract, on-premises and AWS cloud discovery,
Pydantic schema validation, per-resource error isolation, and registry orchestration.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest
from pydantic import BaseModel, ConfigDict, Field

from monitoring.collectors.aws_collector import AWSEC2Stats, AWSCollector
from monitoring.collectors.base import BaseCollector, safe_collector
from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.registry import CollectorRegistry
from monitoring.formatters.telemetry import (
    CollectorErrorCategory,
    CollectorErrorRecord,
    CollectorResult,
    DiscoveredResource,
)


class DummyMetricSchema(BaseModel):
    """Test schema for metric validation."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    metric_a: float = Field(..., ge=0.0, le=100.0)
    metric_b: Optional[int] = Field(default=None, ge=0)


class DummyWorkingCollector(BaseCollector):
    """Concrete collector implementation for testing BaseCollector contract."""

    def __init__(self, name: str = "DummyWorkingCollector") -> None:
        super().__init__(
            name=name,
            source="on_prem",
            provider="local",
            schema_model=DummyMetricSchema,
        )

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        return {"metric_a": 55.5, "metric_b": 10}


class DummyFailingCollector(BaseCollector):
    """Collector that simulates a runtime collection error."""

    def __init__(self) -> None:
        super().__init__(
            name="DummyFailingCollector",
            source="on_prem",
            provider="local",
            schema_model=DummyMetricSchema,
        )

    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        raise RuntimeError("Simulated sensor communication breakdown.")


class TestBaseCollectorContract:
    """Test suite verifying BaseCollector interface, discovery, validation, and execution."""

    def test_default_on_prem_discovery(self) -> None:
        """Verify discover() provides resilient on-premises host identity."""
        collector = DummyWorkingCollector()
        discovered = collector.discover()

        assert len(discovered) == 1
        res = discovered[0]
        assert isinstance(res, DiscoveredResource)
        assert res.source == "on_prem"
        assert res.provider == "local"
        assert res.resource_type == "physical_server"
        assert len(res.resource_id) > 0
        assert res.hostname is not None
        assert res.operating_system in ("windows", "linux")

    def test_validate_valid_metrics(self) -> None:
        """Verify validate() successfully checks metrics against schema_model."""
        collector = DummyWorkingCollector()
        metrics = {"metric_a": 42.0, "metric_b": 5}
        validated, errors = collector.validate(metrics, resource_id="res-01")

        assert len(errors) == 0
        assert validated["metric_a"] == 42.0
        assert validated["metric_b"] == 5

    def test_validate_invalid_metrics_creates_error_record(self) -> None:
        """Verify validate() catches invalid values and produces VALIDATION_ERROR record."""
        collector = DummyWorkingCollector()
        # metric_a exceeds 100.0 limit
        metrics = {"metric_a": 150.0}
        validated, errors = collector.validate(metrics, resource_id="res-01")

        assert validated == {}
        assert len(errors) == 1
        assert errors[0].error_code == CollectorErrorCategory.VALIDATION_ERROR
        assert errors[0].resource_id == "res-01"
        assert errors[0].collector_name == "DummyWorkingCollector"

    def test_run_lifecycle_success(self) -> None:
        """Verify run() coordinates discover -> collect -> validate successfully."""
        collector = DummyWorkingCollector()
        results = collector.run()

        assert len(results) == 1
        res = results[0]
        assert isinstance(res, CollectorResult)
        assert res.status == "success"
        assert res.collector_name == "DummyWorkingCollector"
        assert res.metrics["metric_a"] == 55.5
        assert len(res.errors) == 0

    def test_run_lifecycle_handles_resource_error_without_crashing(self) -> None:
        """Verify run() captures per-resource exceptions without terminating the batch."""
        collector = DummyFailingCollector()
        results = collector.run()

        assert len(results) == 1
        res = results[0]
        assert res.status == "error"
        assert len(res.errors) == 1
        assert res.errors[0].error_code == CollectorErrorCategory.COLLECTION_ERROR
        assert "Simulated sensor communication breakdown" in res.errors[0].message


class TestAWSCollector:
    """Test suite for AWSCollector EC2 discovery and CloudWatch metric collection."""

    def test_aws_collector_initialization_and_schema(self) -> None:
        """Verify AWSCollector binds AWSEC2Stats and cloud source metadata."""
        collector = AWSCollector(region_name="ap-south-1")
        assert collector.name == "AWSCollector"
        assert collector.source == "cloud"
        assert collector.provider == "aws"
        assert collector.region_name == "ap-south-1"
        assert collector.schema_model is AWSEC2Stats

    def test_aws_discover_ec2_instances(self) -> None:
        """Verify discover() transforms EC2 DescribeInstances into DiscoveredResource list."""
        mock_ec2 = MagicMock()
        mock_ec2.describe_instances.return_value = {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": "i-0123456789abcdef0",
                            "InstanceType": "t3.medium",
                            "State": {"Name": "running"},
                            "Placement": {"AvailabilityZone": "ap-south-1a"},
                            "Architecture": "x86_64",
                            "Hypervisor": "xen",
                            "VirtualizationType": "hvm",
                            "PrivateDnsName": "ip-10-0-1-5.ap-south-1.compute.internal",
                            "PlatformDetails": "Linux/UNIX",
                            "Tags": [
                                {"Key": "Name", "Value": "greenops-production-worker"},
                                {"Key": "Environment", "Value": "production"},
                            ],
                        }
                    ]
                }
            ]
        }

        collector = AWSCollector(region_name="ap-south-1", ec2_client=mock_ec2)
        discovered = collector.discover()

        assert len(discovered) == 1
        res = discovered[0]
        assert res.resource_id == "i-0123456789abcdef0"
        assert res.resource_name == "greenops-production-worker"
        assert res.source == "cloud"
        assert res.provider == "aws"
        assert res.resource_type == "ec2_instance"
        assert res.region == "ap-south-1"
        assert res.operating_system == "linux"
        assert res.metadata["instance_type"] == "t3.medium"
        assert res.metadata["tags"]["Environment"] == "production"

    def test_aws_collect_cloudwatch_metrics(self) -> None:
        """Verify collect() queries CloudWatch statistics for target EC2 instance."""
        mock_cw = MagicMock()

        def mock_get_stats(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            metric = kwargs.get("MetricName")
            if metric == "CPUUtilization":
                return {"Datapoints": [{"Average": 28.5}]}
            elif metric == "NetworkIn":
                return {"Datapoints": [{"Sum": 1048576.0}]}
            elif metric == "NetworkOut":
                return {"Datapoints": [{"Sum": 524288.0}]}
            elif metric == "DiskReadBytes":
                return {"Datapoints": [{"Sum": 20480.0}]}
            elif metric == "DiskWriteBytes":
                return {"Datapoints": [{"Sum": 40960.0}]}
            elif metric == "StatusCheckFailed":
                return {"Datapoints": [{"Maximum": 0.0}]}
            return {"Datapoints": []}

        mock_cw.get_metric_statistics.side_effect = mock_get_stats

        target_res = DiscoveredResource(
            resource_id="i-0123456789abcdef0",
            resource_type="ec2_instance",
            source="cloud",
            provider="aws",
            resource_name="greenops-worker",
        )

        collector = AWSCollector(region_name="ap-south-1", cloudwatch_client=mock_cw)
        metrics = collector.collect(target_res)

        assert metrics is not None
        assert metrics["cpu_utilization_percent"] == 28.5
        assert metrics["network_in_bytes"] == 1048576.0
        assert metrics["network_out_bytes"] == 524288.0
        assert metrics["disk_read_bytes"] == 20480.0
        assert metrics["disk_write_bytes"] == 40960.0
        assert metrics["status_check_failed"] == 0.0
        # Preserves None for metrics without datapoints
        assert metrics["disk_read_ops"] is None
        assert metrics["disk_write_ops"] is None

    def test_aws_collect_none_when_called_without_resource(self) -> None:
        """Verify collect() safely returns None when called without a resource."""
        collector = AWSCollector()
        assert collector.collect(None) is None


class TestCollectorRegistry:
    """Test suite for CollectorRegistry orchestration and lifecycle management."""

    def test_registry_registration_and_lookup(self) -> None:
        """Verify registering and looking up collectors."""
        reg = CollectorRegistry()
        c1 = DummyWorkingCollector(name="c1")
        reg.register(c1, enabled=True)

        assert reg.get("c1") is c1
        assert reg.is_enabled("c1") is True
        assert len(reg.get_enabled()) == 1
        assert len(reg.get_all()) == 1

    def test_registry_type_checking(self) -> None:
        """Verify TypeError when registering an invalid non-collector object."""
        reg = CollectorRegistry()
        with pytest.raises(TypeError, match="Expected collector deriving from BaseCollector"):
            reg.register("invalid_string_object")  # type: ignore[arg-type]

    def test_registry_enable_disable_toggle(self) -> None:
        """Verify toggling active collector state."""
        reg = CollectorRegistry()
        c1 = DummyWorkingCollector(name="c1")
        reg.register(c1, enabled=True)

        reg.disable("c1")
        assert reg.is_enabled("c1") is False
        assert len(reg.get_enabled()) == 0
        assert len(reg.get_all()) == 1

        reg.enable("c1")
        assert reg.is_enabled("c1") is True
        assert len(reg.get_enabled()) == 1

    def test_registry_unregister(self) -> None:
        """Verify removing a collector from the registry."""
        reg = CollectorRegistry()
        c1 = DummyWorkingCollector(name="c1")
        reg.register(c1)

        removed = reg.unregister("c1")
        assert removed is c1
        assert reg.get("c1") is None
        assert len(reg.get_all()) == 0

    def test_registry_run_all_aggregates_and_isolates_errors(self) -> None:
        """Verify run_all() aggregates active collectors and isolates crashes."""
        reg = CollectorRegistry()
        working = DummyWorkingCollector(name="working_col")
        failing = DummyFailingCollector()
        disabled = DummyWorkingCollector(name="disabled_col")

        reg.register(working, enabled=True)
        reg.register(failing, enabled=True)
        reg.register(disabled, enabled=False)

        results = reg.run_all()

        # Disabled collector should NOT produce results
        col_names = [r.collector_name for r in results]
        assert "working_col" in col_names
        assert "DummyFailingCollector" in col_names
        assert "disabled_col" not in col_names

        # Working collector produced success
        working_res = next(r for r in results if r.collector_name == "working_col")
        assert working_res.status == "success"

        # Failing collector produced error envelope rather than raising
        failing_res = next(r for r in results if r.collector_name == "DummyFailingCollector")
        assert failing_res.status == "error"

    def test_registry_create_default_factory(self) -> None:
        """Verify create_default() registers standard hardware collectors."""
        reg = CollectorRegistry.create_default(include_aws=False)
        names = [c.name for c in reg.get_enabled()]

        assert "CPUCollector" in names
        assert "MemoryCollector" in names
        assert "DiskCollector" in names
        assert "NetworkCollector" in names
        assert "AWSCollector" not in names

