"""Unit and Integration Tests for GreenOps Internal Prometheus Metrics Exposition Server."""

from __future__ import annotations

import time
import requests
import pytest
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)
from monitoring.services.metrics_server import PrometheusMetricsServer


def _create_sample_payload() -> SystemTelemetryPayload:
    return SystemTelemetryPayload(
        server_id="test-prom-srv",
        hostname="metrics-test-node",
        cpu=CPUStats(usage_percent=42.5, logical_cores=8, physical_cores=4),
        memory=MemoryStats(
            total_bytes=16000000000,
            used_bytes=8000000000,
            available_bytes=8000000000,
            usage_percent=50.0,
        ),
        disk=DiskStats(
            total_bytes=500000000000,
            used_bytes=250000000000,
            free_bytes=250000000000,
            usage_percent=50.0,
        ),
        network=NetworkStats(
            bytes_sent=1024000,
            bytes_recv=2048000,
            tx_throughput_bps=81920.0,
            rx_throughput_bps=163840.0,
        ),
    )


class TestPrometheusMetricsServer:
    """Test suite for Prometheus exposition renderer and HTTP server."""

    def test_render_exposition_format(self) -> None:
        """Verify generated exposition text conforms to Prometheus line format."""
        server = PrometheusMetricsServer(host="127.0.0.1", port=9199)
        text = server.render_exposition()

        assert "# HELP greenops_agent_up" in text
        assert "# TYPE greenops_agent_up gauge" in text
        assert "greenops_agent_up 1" in text
        assert "greenops_agent_uptime_seconds" in text
        assert "greenops_agent_collections_total 0" in text

    def test_update_sample_updates_rendered_output(self) -> None:
        """Verify update_sample injects live system metrics into exposition text."""
        server = PrometheusMetricsServer(host="127.0.0.1", port=9198)
        payload = _create_sample_payload()

        server.update_sample(sample=payload, buffer_depth=3, outbox_pending=1)
        text = server.render_exposition()

        assert "greenops_agent_collections_total 1" in text
        assert "greenops_agent_buffer_depth 3" in text
        assert "greenops_agent_outbox_pending 1" in text
        assert "greenops_cpu_usage_percent 42.5" in text
        assert "greenops_memory_usage_percent 50.0" in text
        assert "greenops_network_tx_throughput_bps 81920.0" in text
        assert "greenops_network_rx_throughput_bps 163840.0" in text

    def test_handler_endpoints_dispatch(self) -> None:
        """Verify request handler dispatches /metrics, /health, and 404 responses correctly."""
        from io import BytesIO
        from unittest.mock import MagicMock
        from monitoring.services.metrics_server import _PrometheusMetricsHandler

        server = PrometheusMetricsServer()
        payload = _create_sample_payload()
        server.update_sample(payload, buffer_depth=2, outbox_pending=1)

        # Mock handler instance
        handler = _PrometheusMetricsHandler.__new__(_PrometheusMetricsHandler)
        handler.server = MagicMock()
        handler.server.metrics_server = server
        handler.wfile = BytesIO()
        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()

        # 1. Test /metrics
        handler.path = "/metrics"
        handler.do_GET()
        metrics_output = handler.wfile.getvalue().decode("utf-8")
        assert "greenops_agent_up 1" in metrics_output
        assert "greenops_cpu_usage_percent 42.5" in metrics_output
        assert "greenops_memory_usage_percent 50.0" in metrics_output
        assert "greenops_agent_buffer_depth 2" in metrics_output
        assert "greenops_agent_outbox_pending 1" in metrics_output

        # 2. Test /health
        handler.wfile = BytesIO()
        handler.path = "/health"
        handler.do_GET()
        health_output = handler.wfile.getvalue().decode("utf-8")
        assert '"status": "healthy"' in health_output
        assert '"service": "greenops-metrics-server"' in health_output

        # 3. Test 404 for unknown path
        handler.wfile = BytesIO()
        handler.path = "/unknown_resource"
        handler.do_GET()
        assert b"Not Found" in handler.wfile.getvalue()

    def test_server_lifecycle(self) -> None:
        """Verify server start and stop manage internal state safely."""
        server = PrometheusMetricsServer(host="127.0.0.1", port=0)
        try:
            started = server.start()
            if started:
                assert server.is_running is True
        finally:
            server.stop()
            assert server.is_running is False
