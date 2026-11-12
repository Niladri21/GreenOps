"""GreenOps Monitoring AWS Cloud Metrics Collector.

Discovers EC2 virtual machine instances and extracts CloudWatch infrastructure
telemetry (CPU utilization, network throughput, disk I/O, status checks)
conforming to the unified BaseCollector contract and AWSEC2Stats schema.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Union

from pydantic import BaseModel, ConfigDict, Field

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import (
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )

logger = logging.getLogger("greenops.monitoring.collectors.AWSCollector")

# Optional Boto3 Integration for environments without AWS SDK preinstalled
try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

    BOTO3_AVAILABLE = True
except ImportError:
    boto3 = None  # type: ignore[assignment]
    BotoCoreError = Exception  # type: ignore[assignment,misc]
    ClientError = Exception  # type: ignore[assignment,misc]
    NoCredentialsError = Exception  # type: ignore[assignment,misc]
    BOTO3_AVAILABLE = False


class AWSEC2Stats(BaseModel):
    """Validated CloudWatch metrics for an AWS EC2 instance.

    Preserves None for metrics without reporting datapoints rather than
    fabricating synthetic zeros.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    cpu_utilization_percent: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Average CPU utilization percentage over the sampling window.",
    )
    network_in_bytes: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total inbound network traffic across all network interfaces in bytes.",
    )
    network_out_bytes: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total outbound network traffic across all network interfaces in bytes.",
    )
    disk_read_bytes: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total bytes read from EBS or instance store volumes.",
    )
    disk_write_bytes: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total bytes written to EBS or instance store volumes.",
    )
    disk_read_ops: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total completed read operations count.",
    )
    disk_write_ops: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Total completed write operations count.",
    )
    status_check_failed: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Maximum status check failure score (0.0 = passed, 1.0 = failed).",
    )
    observed_at: Optional[datetime] = Field(
        default=None,
        description="Observation timestamp from the latest CloudWatch metric datapoint.",
    )


class AWSCollector(BaseCollector):
    """Collector for AWS cloud infrastructure telemetry via EC2 and CloudWatch APIs.

    Discovers active EC2 instances in the target region and extracts
    operational metrics using AWS CloudWatch statistics queries.
    """

    def __init__(
        self,
        region_name: Optional[str] = None,
        session: Optional[Any] = None,
        ec2_client: Optional[Any] = None,
        cloudwatch_client: Optional[Any] = None,
    ) -> None:
        """Initialize AWSCollector with optional client injection for testing.

        Args:
            region_name: Optional AWS region string (e.g. 'ap-south-1', 'us-east-1').
            session: Optional pre-configured boto3.Session.
            ec2_client: Optional injected EC2 client (for testing/mocking).
            cloudwatch_client: Optional injected CloudWatch client (for testing/mocking).
        """
        super().__init__(
            name="AWSCollector",
            source="cloud",
            provider="aws",
            schema_model=AWSEC2Stats,
        )
        self.region_name: Optional[str] = region_name
        self._session: Optional[Any] = session
        self._ec2_client: Optional[Any] = ec2_client
        self._cloudwatch_client: Optional[Any] = cloudwatch_client

    def _get_session(self) -> Optional[Any]:
        """Resolve or initialize the Boto3 session."""
        if self._session is not None:
            return self._session
        if not BOTO3_AVAILABLE:
            return None
        try:
            self._session = boto3.Session(region_name=self.region_name)
            return self._session
        except Exception as exc:
            self.logger.warning("Failed to establish AWS boto3 Session: %s", exc)
            return None

    def _get_ec2(self) -> Optional[Any]:
        """Obtain an active EC2 client."""
        if self._ec2_client is not None:
            return self._ec2_client
        session = self._get_session()
        if session is None:
            return None
        try:
            self._ec2_client = session.client("ec2", region_name=self.region_name)
            return self._ec2_client
        except Exception as exc:
            self.logger.warning("Failed to create EC2 client: %s", exc)
            return None

    def _get_cloudwatch(self) -> Optional[Any]:
        """Obtain an active CloudWatch client."""
        if self._cloudwatch_client is not None:
            return self._cloudwatch_client
        session = self._get_session()
        if session is None:
            return None
        try:
            self._cloudwatch_client = session.client("cloudwatch", region_name=self.region_name)
            return self._cloudwatch_client
        except Exception as exc:
            self.logger.warning("Failed to create CloudWatch client: %s", exc)
            return None

    def discover(self) -> List[DiscoveredResource]:
        """Discover active EC2 instances in the configured AWS region.

        Queries the EC2 `DescribeInstances` API, filters out terminated
        instances, and constructs standardized `DiscoveredResource` records.

        Returns:
            List[DiscoveredResource]: Discovered EC2 instances.
        """
        ec2 = self._get_ec2()
        if ec2 is None:
            self.logger.warning(
                "AWSCollector cannot discover resources: EC2 client unavailable (boto3 SDK may not be installed)."
            )
            return []

        discovered: List[DiscoveredResource] = []
        try:
            # Query non-terminated instances
            response = ec2.describe_instances(
                Filters=[
                    {
                        "Name": "instance-state-name",
                        "Values": ["running", "pending", "stopping", "stopped"],
                    }
                ]
            )

            for reservation in response.get("Reservations", []):
                for inst in reservation.get("Instances", []):
                    instance_id = inst.get("InstanceId")
                    if not instance_id:
                        continue

                    # Extract display name from Tags
                    name_tag: Optional[str] = None
                    tags_dict: Dict[str, str] = {}
                    for tag in inst.get("Tags", []):
                        k = tag.get("Key")
                        v = tag.get("Value", "")
                        if k:
                            tags_dict[k] = v
                            if k.lower() == "name":
                                name_tag = v

                    resource_name = name_tag or instance_id
                    placement = inst.get("Placement", {})
                    az = placement.get("AvailabilityZone")
                    # Derive region from availability zone (e.g. ap-south-1a -> ap-south-1)
                    derived_region = (
                        az[:-1] if az and az[-1].isalpha() and az[-2].isdigit() else self.region_name
                    )

                    platform_raw = inst.get("PlatformDetails") or inst.get("Platform")
                    os_family = "windows" if (platform_raw and "win" in platform_raw.lower()) else "linux"

                    resource = DiscoveredResource(
                        resource_id=instance_id,
                        resource_type="ec2_instance",
                        source="cloud",
                        provider="aws",
                        resource_name=resource_name,
                        hostname=inst.get("PrivateDnsName") or inst.get("PublicDnsName"),
                        region=derived_region,
                        environment="cloud",
                        instance_type=inst.get("InstanceType"),
                        operating_system=os_family,
                        status=inst.get("State", {}).get("Name", "healthy"),
                        metadata={
                            "instance_type": inst.get("InstanceType"),
                            "state": inst.get("State", {}).get("Name"),
                            "availability_zone": az,
                            "architecture": inst.get("Architecture"),
                            "hypervisor": inst.get("Hypervisor"),
                            "virtualization_type": inst.get("VirtualizationType"),
                            "tags": tags_dict,
                        },
                    )
                    discovered.append(resource)

        except (ClientError, BotoCoreError, NoCredentialsError) as aws_err:
            self.logger.error("AWS EC2 instance discovery failed: %s", aws_err)
            return []
        except Exception as exc:
            self.logger.error("Unexpected error during EC2 discovery: %s", exc, exc_info=True)
            return []

        return discovered

    def _query_metric_datapoint(
        self,
        cloudwatch: Any,
        instance_id: str,
        metric_name: str,
        namespace: str = "AWS/EC2",
        period: int = 300,
        stat: str = "Average",
    ) -> Tuple[Optional[float], Optional[datetime]]:
        """Helper to fetch a single CloudWatch statistic and its observation timestamp."""
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=10)

        try:
            res = cloudwatch.get_metric_statistics(
                Namespace=namespace,
                MetricName=metric_name,
                Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
                StartTime=start_time,
                EndTime=end_time,
                Period=period,
                Statistics=[stat],
            )
            datapoints = res.get("Datapoints", [])
            if not datapoints:
                return None, None

            # Sort datapoints to pick the latest observation
            datapoints.sort(key=lambda d: d.get("Timestamp", datetime.min))
            latest = datapoints[-1]
            val = latest.get(stat)
            ts = latest.get("Timestamp")
            if ts is not None and isinstance(ts, datetime) and ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return (float(val) if val is not None else None), ts
        except Exception as exc:
            self.logger.debug(
                "Metric query failed for %s/%s: %s",
                instance_id,
                metric_name,
                exc,
            )
            return None, None

    def _query_metric_average(
        self,
        cloudwatch: Any,
        instance_id: str,
        metric_name: str,
        namespace: str = "AWS/EC2",
        period: int = 300,
        stat: str = "Average",
    ) -> Optional[float]:
        """Helper to fetch a single CloudWatch statistic for an EC2 instance."""
        val, _ = self._query_metric_datapoint(
            cloudwatch=cloudwatch,
            instance_id=instance_id,
            metric_name=metric_name,
            namespace=namespace,
            period=period,
            stat=stat,
        )
        return val

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Collect CloudWatch telemetry for the specified EC2 instance.

        Args:
            resource: Target EC2 instance DiscoveredResource. If None, returns None.

        Returns:
            Optional[Dict[str, Any]]: CloudWatch metrics conforming to AWSEC2Stats.
        """
        if resource is None or not resource.resource_id:
            self.logger.debug("AWSCollector.collect() called without a target resource.")
            return None

        cw = self._get_cloudwatch()
        if cw is None:
            self.logger.warning("CloudWatch client unavailable for metric extraction (boto3 may not be installed).")
            return None

        instance_id = resource.resource_id
        timestamps: List[datetime] = []

        # Query standard EC2 CloudWatch metrics with timestamp extraction
        raw_cpu, cpu_ts = self._query_metric_datapoint(
            cw, instance_id, "CPUUtilization", stat="Average"
        )
        cpu_util = float(max(0.0, min(100.0, raw_cpu))) if raw_cpu is not None else None
        if cpu_ts:
            timestamps.append(cpu_ts)

        net_in, net_in_ts = self._query_metric_datapoint(cw, instance_id, "NetworkIn", stat="Sum")
        net_in = float(max(0.0, net_in)) if net_in is not None else None
        if net_in_ts:
            timestamps.append(net_in_ts)

        net_out, net_out_ts = self._query_metric_datapoint(cw, instance_id, "NetworkOut", stat="Sum")
        net_out = float(max(0.0, net_out)) if net_out is not None else None
        if net_out_ts:
            timestamps.append(net_out_ts)

        disk_read, disk_r_ts = self._query_metric_datapoint(cw, instance_id, "DiskReadBytes", stat="Sum")
        disk_read = float(max(0.0, disk_read)) if disk_read is not None else None
        if disk_r_ts:
            timestamps.append(disk_r_ts)

        disk_write, disk_w_ts = self._query_metric_datapoint(cw, instance_id, "DiskWriteBytes", stat="Sum")
        disk_write = float(max(0.0, disk_write)) if disk_write is not None else None
        if disk_w_ts:
            timestamps.append(disk_w_ts)

        disk_read_ops, r_ops_ts = self._query_metric_datapoint(cw, instance_id, "DiskReadOps", stat="Sum")
        disk_read_ops = float(max(0.0, disk_read_ops)) if disk_read_ops is not None else None
        if r_ops_ts:
            timestamps.append(r_ops_ts)

        disk_write_ops, w_ops_ts = self._query_metric_datapoint(cw, instance_id, "DiskWriteOps", stat="Sum")
        disk_write_ops = float(max(0.0, disk_write_ops)) if disk_write_ops is not None else None
        if w_ops_ts:
            timestamps.append(w_ops_ts)

        status_failed, status_ts = self._query_metric_datapoint(
            cw, instance_id, "StatusCheckFailed", stat="Maximum"
        )
        status_failed = float(max(0.0, status_failed)) if status_failed is not None else None
        if status_ts:
            timestamps.append(status_ts)

        latest_observed = max(timestamps) if timestamps else None

        return {
            "cpu_utilization_percent": cpu_util,
            "network_in_bytes": net_in,
            "network_out_bytes": net_out,
            "disk_read_bytes": disk_read,
            "disk_write_bytes": disk_write,
            "disk_read_ops": disk_read_ops,
            "disk_write_ops": disk_write_ops,
            "status_check_failed": status_failed,
            "observed_at": latest_observed,
        }

