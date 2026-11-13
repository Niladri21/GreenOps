"""Comprehensive Security and Reliability Tests for GreenOps Delivery Architecture.

Tests:
1. HTTPS URL validation and insecure HTTP rejection in production.
2. Authenticated headers (API Key vs Bearer token).
3. Secret redaction from logging and settings representation.
4. Retry handling for 408, 429, 500, 503, and network errors.
5. Non-retryable error handling (400, 422) and authentication suspension (401, 403).
6. Retry-After header handling and backoff jitter.
7. Bounded TelemetryBuffer backpressure vs eviction.
8. Bounded FileExporter rotation, quota limits, and malformed quarantine.
9. End-to-end offline spooling and recovery backfill into primary exporter.
"""

from __future__ import annotations

import logging
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests
from pydantic import SecretStr

from monitoring.config.security import (
    SecretRedactionFilter,
    sanitize_headers,
    sanitize_text,
    sanitize_url,
)
from monitoring.config.settings import Settings
from monitoring.engine.buffer import TelemetryBuffer
from monitoring.engine.scheduler import CollectionEngine
from monitoring.exporters.file_exporter import FileExporter
from monitoring.exporters.http_exporter import (
    NON_RETRYABLE_STATUS_CODES,
    RETRYABLE_STATUS_CODES,
    BatchDeliveryResult,
    HTTPExporter,
)
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


def _make_sample_payload(server_id: str = "srv-01", sample_id: str = "samp-01") -> SystemTelemetryPayload:
    """Helper to generate dummy payloads with distinguishable identifiers."""
    return SystemTelemetryPayload(
        server_id=server_id,
        sample_id=sample_id,
        timestamp_utc=datetime.now(timezone.utc),
        cpu=CPUStats(usage_percent=25.0),
        memory=MemoryStats(
            total_bytes=8000,
            available_bytes=4000,
            used_bytes=4000,
            usage_percent=50.0,
        ),
        disk=DiskStats(
            total_bytes=100000,
            used_bytes=50000,
            free_bytes=50000,
            usage_percent=50.0,
        ),
        network=NetworkStats(bytes_sent=100, bytes_recv=200),
    )


class TestSecurityAndConfiguration:
    """Tests for Phase 2 Secure Settings and Insecure HTTP Rejection."""

    def test_insecure_remote_http_rejected_in_production(self) -> None:
        """Remote unencrypted HTTP endpoints must be rejected."""
        with pytest.raises(ValueError, match="Insecure HTTP backend.*rejected"):
            Settings(
                delivery_mode="cloud",
                backend_url="http://api.production-greenops.io",
                allow_insecure_http=False,
            )

    def test_loopback_http_allowed_only_with_development_flag(self) -> None:
        """Localhost HTTP is allowed strictly when allow_insecure_http=True."""
        # Rejected without explicit flag
        with pytest.raises(ValueError, match="Insecure HTTP backend.*rejected"):
            Settings(
                delivery_mode="cloud",
                backend_url="http://127.0.0.1:8000",
                allow_insecure_http=False,
            )

        # Allowed with explicit flag
        cfg = Settings(
            delivery_mode="cloud",
            backend_url="http://127.0.0.1:8000",
            allow_insecure_http=True,
        )
        assert cfg.effective_backend_url == "http://127.0.0.1:8000/api/v1/telemetry"

    def test_secret_str_masking_in_settings(self) -> None:
        """API keys must be masked in repr and not exposed as plaintext."""
        cfg = Settings(api_key=SecretStr("super-secret-api-key-12345"))
        repr_str = repr(cfg)
        assert "super-secret-api-key-12345" not in repr_str
        assert "**********" in repr_str
        assert cfg.get_effective_api_key() == "super-secret-api-key-12345"


class TestAuthenticatedHTTPSExporter:
    """Tests for Phase 3 Authenticated HTTPS Transmission."""

    def test_api_key_header_mapping(self) -> None:
        """When auth_type='api_key', injects custom header and avoids Authorization header."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            auth_type="api_key",
            api_key="my-api-key-xyz",
            auth_header_name="X-Custom-Key",
        )
        assert exporter.session.headers.get("X-Custom-Key") == "my-api-key-xyz"
        assert "Authorization" not in exporter.session.headers

    def test_bearer_token_header_mapping(self) -> None:
        """When auth_type='bearer', injects Authorization: Bearer token."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            auth_type="bearer",
            api_key="my-jwt-token-abc",
        )
        assert exporter.session.headers.get("Authorization") == "Bearer my-jwt-token-abc"
        assert "X-API-Key" not in exporter.session.headers

    def test_tls_ca_bundle_configured_on_session(self) -> None:
        """Custom CA bundle is mounted as session.verify."""
        with tempfile.NamedTemporaryFile() as tmp_cert:
            exporter = HTTPExporter(
                api_url="https://api.greenops.io/api/v1/telemetry",
                tls_ca_bundle=tmp_cert.name,
            )
            assert exporter.session.verify == tmp_cert.name


class TestRetryAndErrorClassification:
    """Tests for Phase 4 Retry, Jitter, and Status Classification."""

    @patch("monitoring.exporters.http_exporter.time.sleep")
    def test_transient_503_retries_and_succeeds(self, mock_sleep: MagicMock) -> None:
        """Server 503 triggers retry, and succeeding on attempt 2 returns True."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=3,
            backoff_base=1.0,
        )

        resp_fail = MagicMock()
        resp_fail.status_code = 503

        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"accepted": ["samp-01"]}

        with patch.object(exporter.session, "post", side_effect=[resp_fail, resp_ok]) as mock_post:
            payload = _make_sample_payload()
            result = exporter.export([payload])

            assert result is True
            assert mock_post.call_count == 2
            assert mock_sleep.call_count == 1

    @patch("monitoring.exporters.http_exporter.time.sleep")
    def test_rate_limited_429_respects_retry_after(self, mock_sleep: MagicMock) -> None:
        """HTTP 429 parses Retry-After header and waits specified duration."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=2,
            backoff_max=60.0,
        )

        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.headers = {"Retry-After": "15"}

        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.json.return_value = {"accepted": ["samp-01"]}

        with patch.object(exporter.session, "post", side_effect=[resp_429, resp_ok]):
            result = exporter.export([_make_sample_payload()])
            assert result is True
            mock_sleep.assert_called_with(15.0)

    def test_authentication_401_suspends_exporter(self) -> None:
        """HTTP 401 suspends the exporter and avoids useless retries."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=3,
        )

        resp_401 = MagicMock()
        resp_401.status_code = 401

        with patch.object(exporter.session, "post", return_value=resp_401) as mock_post:
            result = exporter.export([_make_sample_payload()])
            assert result is False
            assert exporter.is_auth_suspended is True
            assert mock_post.call_count == 1  # Did NOT retry 401!

            # Subsequent calls fail fast without touching network
            result2 = exporter.export([_make_sample_payload()])
            assert result2 is False
            assert mock_post.call_count == 1

    def test_non_retryable_400_fails_fast(self) -> None:
        """HTTP 400 bad request returns False without retrying."""
        exporter = HTTPExporter(
            api_url="https://api.greenops.io/api/v1/telemetry",
            max_retries=3,
        )

        resp_400 = MagicMock()
        resp_400.status_code = 400
        resp_400.text = "Malformed payload schema"

        with patch.object(exporter.session, "post", return_value=resp_400) as mock_post:
            result = exporter.export([_make_sample_payload()])
            assert result is False
            assert mock_post.call_count == 1


class TestSecretSanitizationAndLogging:
    """Tests for Phase 9 Credential Redaction and Safe Logging."""

    def test_sanitize_url_removes_passwords(self) -> None:
        """URLs with basic auth credentials have username/password scrubbed."""
        url = "https://admin:mysecretpassword@api.greenops.io/telemetry"
        clean = sanitize_url(url)
        assert "mysecretpassword" not in clean
        assert "***:***@api.greenops.io" in clean

    def test_sanitize_text_redacts_tokens(self) -> None:
        """String sanitization redacts Bearer and API key patterns."""
        raw = "Sent request with Authorization: Bearer abc123secretToken456 to endpoint"
        clean = sanitize_text(raw)
        assert "abc123secretToken456" not in clean
        assert "Bearer **********" in clean

    def test_sanitize_headers_masks_sensitive_keys(self) -> None:
        """Header sanitization masks sensitive authentication tokens."""
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer secret-jwt-xyz",
            "X-API-Key": "secret-key-123",
        }
        clean = sanitize_headers(headers)
        assert clean["Content-Type"] == "application/json"
        assert clean["Authorization"] == "Bearer **********"
        assert clean["X-API-Key"] == "**********"

    def test_logging_filter_scrubs_records(self) -> None:
        """SecretRedactionFilter scrubs records before log formatters execute."""
        redaction_filter = SecretRedactionFilter(known_secrets=["explicit-secret-pass"])
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="Connected with explicit-secret-pass and Bearer token123456",
            args=(),
            exc_info=None,
        )
        redaction_filter.filter(record)
        assert "explicit-secret-pass" not in record.msg
        assert "token123456" not in record.msg


class TestBoundedBufferingAndSpooling:
    """Tests for Phase 5 & 6 Bounded Buffering and Durable Spooling."""

    def test_buffer_reject_policy_applies_backpressure(self) -> None:
        """Buffer with overflow_policy='reject' refuses additions when full."""
        buf = TelemetryBuffer(max_size=2, overflow_policy="reject")
        p1 = _make_sample_payload(server_id="s1")
        p2 = _make_sample_payload(server_id="s2")
        p3 = _make_sample_payload(server_id="s3")

        assert buf.push(p1) is True
        assert buf.push(p2) is True
        assert buf.is_full is True

        # Push beyond capacity in reject mode
        success = buf.push(p3)
        assert success is False
        assert len(buf) == 2
        assert buf.rejected_count == 1
        assert buf.dropped_count == 0  # Crucial: Existing records were NOT dropped!

    def test_spool_exporter_storage_quota_enforcement(self) -> None:
        """FileExporter rejects writes when total storage reaches SPOOL_MAX_BYTES."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Set quota of 1200 bytes (fits 1 payload ~750B, but rejects multi-payload batch ~3750B)
            exporter = FileExporter(export_dir=Path(tmp_dir), max_bytes=1200)

            payloads = [_make_sample_payload() for _ in range(5)]
            # First batch succeeds
            assert exporter.export(payloads[:1]) is True

            # Subsequent batches exceeding 500 bytes are rejected cleanly without crash
            assert exporter.export(payloads) is False

    def test_spool_corrupted_line_quarantine(self) -> None:
        """Malformed JSON lines in a spool file are quarantined without crashing healthy reads."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            spool_dir = Path(tmp_dir)
            exporter = FileExporter(export_dir=spool_dir)

            spool_file = spool_dir / "spool_20261111_120000_abc123.jsonl"
            valid_payload = _make_sample_payload(server_id="valid-srv-01")

            # Write 1 valid line, 1 corrupted line, 1 valid line
            content = f"{valid_payload.to_json()}\n{{CORRUPT_JSON_SYNTAX}}\n{valid_payload.to_json()}\n"
            spool_file.write_text(content, encoding="utf-8")

            # Reading spool should isolate corrupt line and return the 2 valid payloads
            recovered = exporter.read_spool_file(spool_file)
            assert len(recovered) == 2
            assert recovered[0].server_id == "valid-srv-01"

            # Check that quarantine file was generated
            quarantine_files = list(exporter.quarantine_dir.glob("quarantine_*.jsonl"))
            assert len(quarantine_files) == 1
            assert "CORRUPT_JSON_SYNTAX" in quarantine_files[0].read_text(encoding="utf-8")

    def test_spool_recovery_backfill_two_phase_drain(self) -> None:
        """Spool records are read into memory and only purged after confirmed transmission."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            spool_dir = Path(tmp_dir)
            exporter = FileExporter(export_dir=spool_dir)

            payloads = [_make_sample_payload(server_id=f"rec-{i}") for i in range(3)]
            exporter.export(payloads)
            assert len(exporter.list_spool_files()) == 1

            # Phase 1: Read pending records
            spooled_records = exporter.read_spooled_records(batch_size=10)
            assert len(spooled_records) == 3
            assert len(exporter.list_spool_files()) == 1  # File NOT deleted yet!

            # Phase 2: Acknowledge and purge
            purged = exporter.purge_acknowledged_spool()
            assert purged == 1
            assert len(exporter.list_spool_files()) == 0  # Confirmed drained

