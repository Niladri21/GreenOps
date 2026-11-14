"""Cross-module integration tests verifying Monitoring to Backend schema compatibility."""

import uuid
import pytest
from monitoring.agent.agent import MonitoringAgent
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)

try:
    from app.schemas.monitoring import MetricCreate
    HAS_BACKEND_SCHEMA = True
except ImportError:
    HAS_BACKEND_SCHEMA = False


def test_system_telemetry_to_backend_metric_create_schema():
    """Verify that SystemTelemetryPayload converts cleanly into backend MetricCreate."""
    payload = SystemTelemetryPayload(
        server_id=str(uuid.uuid4()),
        cpu=CPUStats(usage_percent=25.4, logical_cores=8, physical_cores=4),
        memory=MemoryStats(total_bytes=16000000000, used_bytes=8000000000, available_bytes=8000000000, usage_percent=50.0),
        disk=DiskStats(mount_point="C:\\", total_bytes=200000000000, used_bytes=100000000000, free_bytes=100000000000, usage_percent=50.0),
        network=NetworkStats(bytes_sent=5000000, bytes_recv=2000000, tx_throughput_bps=2500000.0, rx_throughput_bps=1200000.0),
    )

    backend_dict = payload.to_backend_metric_dict()
    assert "server_id" in backend_dict
    assert backend_dict["cpu_usage"] == 25.4
    assert backend_dict["memory_usage"] == 50.0
    assert backend_dict["disk_usage"] == 50.0
    assert backend_dict["network_upload_mbps"] == 2.5
    assert backend_dict["network_download_mbps"] == 1.2
    assert backend_dict["source"] == "actual"

    if HAS_BACKEND_SCHEMA:
        metric_create = MetricCreate.model_validate(backend_dict)
        assert str(metric_create.server_id) == backend_dict["server_id"]
        assert metric_create.cpu_usage == 25.4


def test_live_agent_to_backend_metric_create():
    """Verify that a real live harvest sample converts cleanly into backend MetricCreate."""
    agent = MonitoringAgent()
    payload = agent.collect_once()
    assert payload is not None

    backend_dict = payload.to_backend_metric_dict()
    assert "server_id" in backend_dict
    assert isinstance(backend_dict["cpu_usage"], (int, float))
    assert 0.0 <= backend_dict["cpu_usage"] <= 100.0
    assert 0.0 <= backend_dict["memory_usage"] <= 100.0
    assert 0.0 <= backend_dict["disk_usage"] <= 100.0

    if HAS_BACKEND_SCHEMA:
        metric_create = MetricCreate.model_validate(backend_dict)
        assert metric_create.cpu_usage >= 0.0
