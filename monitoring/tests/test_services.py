"""Unit tests for GreenOps Telemetry Services and Backend Transmission."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    HardwareStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)
from monitoring.services.retry_manager import RetryManager
from monitoring.services.telemetry_client import DeliveryResponse, TelemetryClient


def _make_dummy_payload() -> SystemTelemetryPayload:
    return SystemTelemetryPayload(
        server_id="test-srv-uuid",
        hostname="test-host",
        cpu=CPUStats(usage_percent=30.0),
        memory=MemoryStats(
            total_bytes=1000,
            available_bytes=500,
            used_bytes=500,
            usage_percent=50.0,
        ),
        disk=DiskStats(
            total_bytes=1000,
            used_bytes=500,
            free_bytes=500,
            usage_percent=50.0,
        ),
        network=NetworkStats(bytes_sent=100, bytes_recv=200),
        hardware=HardwareStats(
            hostname="test-host",
            operating_system="Linux",
        ),
    )


class TestRetryManager:
    """Test suite for RetryManager backoff intervals and status classification."""

    def test_status_classification(self) -> None:
        """Verify transient vs permanent status codes."""
        rm = RetryManager()
        assert rm.is_retryable_status(503) is True
        assert rm.is_retryable_status(500) is True
        assert rm.is_retryable_status(429) is True
        assert rm.is_retryable_status(408) is True

        assert rm.is_retryable_status(400) is False
        assert rm.is_retryable_status(401) is False
        assert rm.is_retryable_status(404) is False
        assert rm.is_retryable_status(422) is False

    def test_backoff_computation_without_jitter(self) -> None:
        """Verify deterministic exponential doubling when jitter is disabled."""
        rm = RetryManager(backoff_base=2.0, backoff_max=30.0, jitter=False)
        assert rm.compute_backoff(1) == 2.0
        assert rm.compute_backoff(2) == 4.0
        assert rm.compute_backoff(3) == 8.0
        assert rm.compute_backoff(10) == 30.0  # Capped at max

    def test_retry_after_header_parsing(self) -> None:
        """Verify Retry-After header overrides default exponential backoff."""
        rm = RetryManager(backoff_base=1.0)
        backoff = rm.compute_backoff(1, retry_after_header="15")
        assert backoff == 15.0


class TestTelemetryClient:
    """Test suite for TelemetryClient HTTP transmission."""

    def test_send_batch_success(self) -> None:
        """Verify successful HTTP 200 response returns success."""
        client = TelemetryClient(backend_url="https://api.greenops.io/api/v1/telemetry")
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"status": "ok"}

        with patch.object(client.session, "post", return_value=mock_resp) as mock_post:
            payload = _make_dummy_payload()
            res = client.send_batch([payload])
            assert res.success is True
            assert res.status_code == 200
            assert mock_post.call_count == 1

    def test_send_batch_non_retryable_error_aborts(self) -> None:
        """Verify HTTP 422 schema validation error aborts immediately without retry."""
        client = TelemetryClient(
            backend_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=3,
        )
        mock_resp = MagicMock()
        mock_resp.status_code = 422
        mock_resp.text = "Unprocessable Entity"

        with patch.object(client.session, "post", return_value=mock_resp) as mock_post:
            payload = _make_dummy_payload()
            res = client.send_batch([payload])
            assert res.success is False
            assert res.status_code == 422
            assert res.retryable is False
            assert mock_post.call_count == 1  # Aborts on first attempt!

    @patch("monitoring.services.telemetry_client.time.sleep")
    def test_send_batch_transient_error_retries_and_succeeds(self, mock_sleep: MagicMock) -> None:
        """Verify HTTP 503 triggers retry and succeeds on attempt 2."""
        client = TelemetryClient(
            backend_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=2,
            backoff_base=0.1,
        )
        resp_503 = MagicMock(status_code=503, text="Service Unavailable", headers={})
        resp_200 = MagicMock(status_code=200, json=lambda: {"status": "ok"})

        with patch.object(client.session, "post", side_effect=[resp_503, resp_200]) as mock_post:
            payload = _make_dummy_payload()
            res = client.send_batch([payload])
            assert res.success is True
            assert res.status_code == 200
            assert res.retries_attempted == 1
            assert mock_post.call_count == 2
            assert mock_sleep.call_count == 1


class TestTelemetryNormalizationFormat:
    """Test suite for Section 6 normalized JSON telemetry structure."""

    def test_to_normalized_agent_dict(self) -> None:
        """Verify to_normalized_agent_dict matches the Section 6 contract."""
        payload = _make_dummy_payload()
        norm = payload.to_normalized_agent_dict()

        assert norm["agent_id"] == "test-srv-uuid"
        assert norm["hostname"] == "test-host"
        assert norm["agent_version"] == "1.0.0"
        assert "timestamp" in norm
        assert "system" in norm
        assert "cpu" in norm
        assert "memory" in norm
        assert "disk" in norm
        assert "network" in norm

        assert norm["cpu"]["usage_percent"] == 30.0
        assert norm["memory"]["total_bytes"] == 1000
        assert norm["disk"]["total_bytes"] == 1000
        assert norm["network"]["bytes_sent"] == 100
        assert norm["system"]["operating_system"] == "Linux"

