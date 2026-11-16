"""Tests for GreenOps Monitor Backend Client, Authentication, and Retry Management."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

# Ensure greenops-monitor is on sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from backend.authentication import get_auth_headers
from backend.client import BackendClient
from backend.retry import RetryManager
from core.models import CPUStats, TelemetryPayload


def _create_sample_payload() -> TelemetryPayload:
    return TelemetryPayload(
        server_id="test-srv-id",
        collection_interval_seconds=60,
        cpu=CPUStats(usage_percent=45.0),
    )


class TestAuthentication:
    """Test suite for HTTP headers generation."""

    def test_auth_headers_empty(self) -> None:
        """Verify headers when no API key is specified."""
        headers = get_auth_headers(None)
        assert headers["Content-Type"] == "application/json"
        assert headers["Accept"] == "application/json"
        assert "X-API-Key" not in headers
        assert "Authorization" not in headers

    def test_auth_headers_api_key(self) -> None:
        """Verify standard API key header."""
        headers = get_auth_headers("secret-key-12345")
        assert headers["X-API-Key"] == "secret-key-12345"

    def test_auth_headers_jwt_token(self) -> None:
        """Verify JWT token formats as Bearer."""
        jwt = "header.payload.signature"
        headers = get_auth_headers(jwt)
        assert headers["Authorization"] == f"Bearer {jwt}"

    def test_auth_headers_explicit_bearer(self) -> None:
        """Verify explicit Bearer prefix is preserved."""
        bearer_token = "Bearer custom-token-value"
        headers = get_auth_headers(bearer_token)
        assert headers["Authorization"] == bearer_token


class TestRetryManager:
    """Test suite for retry classification and exponential backoff."""

    def test_status_retryability(self) -> None:
        """Verify transient vs permanent status codes."""
        assert RetryManager.is_retryable_status(408) is True
        assert RetryManager.is_retryable_status(429) is True
        assert RetryManager.is_retryable_status(500) is True
        assert RetryManager.is_retryable_status(502) is True
        assert RetryManager.is_retryable_status(503) is True

        assert RetryManager.is_retryable_status(400) is False
        assert RetryManager.is_retryable_status(401) is False
        assert RetryManager.is_retryable_status(403) is False
        assert RetryManager.is_retryable_status(404) is False
        assert RetryManager.is_retryable_status(422) is False

    def test_backoff_calculation(self) -> None:
        """Verify exponential backoff calculation increases and obeys max_delay."""
        rm = RetryManager(base_delay=1.0, max_delay=10.0, jitter_factor=0.0)
        assert rm.calculate_backoff(0) == 1.0
        assert rm.calculate_backoff(1) == 2.0
        assert rm.calculate_backoff(2) == 4.0
        assert rm.calculate_backoff(3) == 8.0
        assert rm.calculate_backoff(4) == 10.0  # Capped at max_delay


class TestBackendClient:
    """Test suite for BackendClient dispatching."""

    def test_unconfigured_backend_does_not_fail(self) -> None:
        """Verify unconfigured client returns False without throwing exceptions."""
        client = BackendClient(base_url=None)
        assert client.is_configured is False
        payload = _create_sample_payload()
        assert client.send_payload(payload) is False

    def test_successful_batch_dispatch(self) -> None:
        """Verify HTTP 200/201 response returns True."""
        client = BackendClient(base_url="http://testbackend:8000", max_retries=1)
        mock_resp = MagicMock()
        mock_resp.status_code = 200

        with patch.object(client.session, "post", return_value=mock_resp) as mock_post:
            payload = _create_sample_payload()
            assert client.send_batch([payload]) is True
            assert mock_post.call_count == 1

    def test_retryable_transient_failure_then_success(self) -> None:
        """Verify client retries on HTTP 503 and succeeds on subsequent try."""
        client = BackendClient(base_url="http://testbackend:8000", max_retries=2)

        resp_fail = MagicMock()
        resp_fail.status_code = 503
        resp_success = MagicMock()
        resp_success.status_code = 200

        with patch.object(client.retry_manager, "sleep_backoff"):
            with patch.object(client.session, "post", side_effect=[resp_fail, resp_success]) as mock_post:
                payload = _create_sample_payload()
                assert client.send_batch([payload]) is True
                assert mock_post.call_count == 2

    def test_non_retryable_401_aborts_immediately(self) -> None:
        """Verify client immediately stops on non-retryable 401 Unauthorized."""
        client = BackendClient(base_url="http://testbackend:8000", max_retries=5)

        resp_unauth = MagicMock()
        resp_unauth.status_code = 401
        resp_unauth.text = "Unauthorized"

        with patch.object(client.session, "post", return_value=resp_unauth) as mock_post:
            payload = _create_sample_payload()
            assert client.send_batch([payload]) is False
            # Should abort immediately after 1 attempt, not retry 5 times
            assert mock_post.call_count == 1
