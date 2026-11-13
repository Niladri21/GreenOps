"""GreenOps Monitoring Secure Authenticated HTTPS Telemetry Exporter.

Transmits telemetry batches to the centralized GreenOps ingestion API over authenticated
HTTPS with strict TLS verification, custom CA bundle support, jittered exponential backoff,
Retry-After header handling, and credential-sanitized diagnostic logging.
"""

from __future__ import annotations

import logging
import random
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

from monitoring.config.settings import settings
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import (
    CommonTelemetryPayload,
    NormalizedTelemetry,
    SystemTelemetryPayload,
)

logger = logging.getLogger("greenops.monitoring.exporters.http")

# Status codes that represent transient network or load issues and MUST be retried
RETRYABLE_STATUS_CODES: Set[int] = {
    408,  # Request Timeout
    429,  # Too Many Requests / Rate Limited
    500,  # Internal Server Error
    502,  # Bad Gateway
    503,  # Service Unavailable
    504,  # Gateway Timeout
}

# Status codes that represent client/contract faults and MUST NOT be retried
NON_RETRYABLE_STATUS_CODES: Set[int] = {
    400,  # Bad Request (malformed telemetry)
    401,  # Unauthorized (invalid or expired credentials)
    403,  # Forbidden (insufficient permissions)
    404,  # Not Found (invalid endpoint path)
    422,  # Unprocessable Entity (schema validation failure)
}


class BatchDeliveryResult:
    """Detailed acknowledgement result from backend ingestion."""

    def __init__(
        self,
        success: bool,
        accepted_ids: List[str],
        duplicate_ids: List[str],
        rejected_ids: List[Tuple[str, str]],
        status_code: Optional[int] = None,
        error_message: Optional[str] = None,
    ) -> None:
        self.success: bool = success
        self.accepted_ids: List[str] = accepted_ids
        self.duplicate_ids: List[str] = duplicate_ids
        self.rejected_ids: List[Tuple[str, str]] = rejected_ids
        self.status_code: Optional[int] = status_code
        self.error_message: Optional[str] = error_message


class HTTPExporter(BaseExporter):
    """Secure HTTPS telemetry exporter with resilient jittered retries."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        auth_type: Optional[str] = None,
        api_key: Optional[str] = None,
        auth_header_name: Optional[str] = None,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
        backoff_base: Optional[float] = None,
        backoff_max: Optional[float] = None,
        tls_verify: Optional[bool] = None,
        tls_ca_bundle: Optional[Union[Path, str]] = None,
        allow_insecure_http: Optional[bool] = None,
    ) -> None:
        """Initialize the HTTP exporter with secure defaults.

        Args:
            api_url: Target ingestion URL (defaults to settings.effective_backend_url).
            auth_type: 'api_key' or 'bearer' (defaults to settings.auth_type).
            api_key: Plaintext token override (defaults to settings.get_effective_api_key()).
            auth_header_name: Header name when auth_type='api_key' (defaults to settings.auth_header_name).
            timeout: Request timeout in seconds (defaults to settings.request_timeout).
            max_retries: Maximum retry attempts for transient faults (defaults to settings.max_retries).
            backoff_base: Base exponential backoff multiplier (defaults to settings.retry_backoff_base).
            backoff_max: Maximum backoff ceiling in seconds (defaults to settings.retry_backoff_max).
            tls_verify: Enforce TLS certificate verification (defaults to settings.tls_verify).
            tls_ca_bundle: Optional path to custom CA bundle (defaults to settings.tls_ca_bundle).
            allow_insecure_http: Development-only override permitting unencrypted loopback HTTP.
        """
        # Resolve target endpoint URL
        resolved_url = api_url or settings.effective_backend_url or "http://localhost:8000/api/v1/telemetry"
        self.api_url: str = resolved_url.strip()

        # Security & Insecure HTTP Validation
        self.allow_insecure_http: bool = (
            allow_insecure_http
            if allow_insecure_http is not None
            else getattr(settings, "allow_insecure_http", False)
        )
        self._validate_endpoint_security(self.api_url, self.allow_insecure_http)

        # Credentials & Authentication
        self.auth_type: str = (auth_type or settings.auth_type).strip().lower()
        self.api_key: Optional[str] = api_key or settings.get_effective_api_key()
        self.auth_header_name: str = auth_header_name or settings.auth_header_name

        # Timeouts & Retries
        self.timeout: float = float(timeout or settings.request_timeout)
        self.max_retries: int = int(max_retries if max_retries is not None else settings.max_retries)
        self.backoff_base: float = float(backoff_base or settings.retry_backoff_base)
        self.backoff_max: float = float(backoff_max or settings.retry_backoff_max)

        # TLS Verification & CA Bundle
        self.tls_verify: bool = tls_verify if tls_verify is not None else settings.tls_verify
        resolved_ca = tls_ca_bundle or settings.tls_ca_bundle
        self.tls_ca_bundle: Optional[str] = str(resolved_ca) if resolved_ca else None

        # State: Authentication suspension on HTTP 401/403
        self._auth_suspended: bool = False
        self._auth_suspension_reason: Optional[str] = None

        # Configure requests Session
        self.session: requests.Session = requests.Session()

        # Mount HTTPAdapter with max_retries=0 to avoid unintended nested retries
        adapter = HTTPAdapter(max_retries=0, pool_connections=10, pool_maxsize=20)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        # Configure TLS on session
        if self.tls_ca_bundle:
            self.session.verify = self.tls_ca_bundle
        else:
            self.session.verify = self.tls_verify

        # Default headers
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "User-Agent": "GreenOps-Monitoring-Agent/2.0",
                "Accept": "application/json",
            }
        )

        # Inject configured authentication header
        self._apply_authentication_headers()

    @staticmethod
    def _validate_endpoint_security(url: str, allow_insecure_http: bool) -> None:
        """Validate URL scheme and prohibit remote plaintext HTTP."""
        parsed = urlparse(url)
        scheme = (parsed.scheme or "").lower()
        hostname = (parsed.hostname or "").lower()

        if scheme == "http":
            is_loopback = hostname in ("localhost", "127.0.0.1", "::1")
            if not allow_insecure_http:
                raise ValueError(
                    f"Insecure HTTP backend '{url}' rejected. An HTTPS backend must be used in production. "
                    "Set allow_insecure_http=True strictly for local loopback testing."
                )
            if not is_loopback:
                raise ValueError(
                    f"Insecure HTTP backend '{url}' rejected. Unencrypted HTTP is restricted to loopback."
                )

    def _apply_authentication_headers(self) -> None:
        """Configure authentication headers according to auth_type without secret leakage."""
        if not self.api_key:
            return

        clean_token = self.api_key.strip()
        if self.auth_type == "bearer":
            self.session.headers["Authorization"] = f"Bearer {clean_token}"
            # Ensure custom header is not leaking simultaneously
            if self.auth_header_name in self.session.headers:
                del self.session.headers[self.auth_header_name]
        else:
            self.session.headers[self.auth_header_name] = clean_token
            # Ensure Authorization header is not leaking simultaneously
            if "Authorization" in self.session.headers:
                del self.session.headers["Authorization"]

    @property
    def is_auth_suspended(self) -> bool:
        """Whether HTTP delivery is currently suspended due to 401/403 credentials rejection."""
        return self._auth_suspended

    def resume_authentication(self, new_api_key: Optional[str] = None) -> None:
        """Clear authentication suspension and optionally update credentials."""
        self._auth_suspended = False
        self._auth_suspension_reason = None
        if new_api_key:
            self.api_key = new_api_key
            self._apply_authentication_headers()
        logger.info("HTTPExporter authentication suspension cleared. Resuming delivery.")

    def _parse_retry_after(self, response: requests.Response) -> Optional[float]:
        """Extract and parse delay seconds from server-provided Retry-After header."""
        header_val = response.headers.get("Retry-After")
        if not header_val:
            return None

        # Format 1: Integer seconds (e.g. "120")
        try:
            sec = float(header_val.strip())
            return max(0.0, sec)
        except ValueError:
            pass

        # Format 2: HTTP-date (e.g. "Wed, 21 Oct 2026 07:28:00 GMT")
        try:
            target_dt = parsedate_to_datetime(header_val)
            diff = (target_dt.timestamp() - time.time())
            return max(0.0, diff)
        except Exception:
            return None

    def _calculate_backoff_delay(self, attempt: int, response: Optional[requests.Response] = None) -> float:
        """Compute exponential backoff delay with randomized full jitter."""
        if response is not None:
            server_delay = self._parse_retry_after(response)
            if server_delay is not None:
                return min(server_delay, self.backoff_max)

        # Exponential backoff: base * 2^attempt
        nominal_delay = self.backoff_base * (2.0 ** attempt)
        capped_delay = min(nominal_delay, self.backoff_max)

        # Full randomized jitter: uniform(0.5, 1.5) around nominal
        jittered = capped_delay * random.uniform(0.5, 1.5)
        return min(max(0.5, jittered), self.backoff_max)

    def export(
        self,
        batch: Sequence[Union[SystemTelemetryPayload, NormalizedTelemetry, CommonTelemetryPayload]],
    ) -> bool:
        """Transmit a batch of telemetry payloads over authenticated HTTPS with retries.

        Preserves BaseExporter contract returning True on successful ingestion,
        and False on failure to trigger local spooling without data loss.

        Args:
            batch: Sequence of validated SystemTelemetryPayload or NormalizedTelemetry instances.

        Returns:
            bool: True if batch was confirmed accepted by backend, False otherwise.
        """
        detailed_result = self.export_batch(batch)
        return detailed_result.success

    def export_batch(
        self,
        batch: Sequence[Union[SystemTelemetryPayload, NormalizedTelemetry, CommonTelemetryPayload]],
    ) -> BatchDeliveryResult:
        """Detailed batch transmission executing retry loops and idempotency parsing."""
        if not batch:
            return BatchDeliveryResult(success=True, accepted_ids=[], duplicate_ids=[], rejected_ids=[])

        # If authentication was suspended due to 401/403, fail fast to avoid wasted retries
        if self._auth_suspended:
            logger.warning(
                "HTTP export aborted: authentication suspended (%s). Spooling %d records.",
                self._auth_suspension_reason or "invalid credentials",
                len(batch),
            )
            return BatchDeliveryResult(
                success=False,
                accepted_ids=[],
                duplicate_ids=[],
                rejected_ids=[],
                status_code=401,
                error_message=self._auth_suspension_reason,
            )

        # Serialize batch safely
        payload_data: List[Dict[str, Any]] = [p.model_dump(mode="json") for p in batch]
        all_sample_ids: List[str] = [
            getattr(p, "sample_id", None) or str(i) for i, p in enumerate(batch)
        ]

        attempt = 0
        last_error_message: Optional[str] = None
        last_status_code: Optional[int] = None

        while attempt <= self.max_retries:
            try:
                response = self.session.post(
                    self.api_url,
                    json=payload_data,
                    timeout=self.timeout,
                )
                last_status_code = response.status_code

                # ==========================================
                # Case 1: Ingestion Success (HTTP 2xx)
                # ==========================================
                if 200 <= response.status_code < 300:
                    accepted_ids, dup_ids, rej_ids = self._parse_backend_acknowledgement(
                        response, all_sample_ids
                    )
                    logger.debug(
                        "Successfully delivered batch of %d records (HTTP %d). Accepted: %d, Duplicates: %d",
                        len(batch),
                        response.status_code,
                        len(accepted_ids),
                        len(dup_ids),
                    )
                    return BatchDeliveryResult(
                        success=True,
                        accepted_ids=accepted_ids,
                        duplicate_ids=dup_ids,
                        rejected_ids=rej_ids,
                        status_code=response.status_code,
                    )

                # ==========================================
                # Case 2: Permanent Authentication Failure (401/403)
                # ==========================================
                if response.status_code in (401, 403):
                    self._auth_suspended = True
                    self._auth_suspension_reason = (
                        f"HTTP {response.status_code}: Credentials rejected by backend."
                    )
                    logger.error(
                        "Authentication failed (%s). Suspending HTTP exporter to protect backend. "
                        "Records will be diverted to local fallback spool.",
                        self._auth_suspension_reason,
                    )
                    return BatchDeliveryResult(
                        success=False,
                        accepted_ids=[],
                        duplicate_ids=[],
                        rejected_ids=[],
                        status_code=response.status_code,
                        error_message=self._auth_suspension_reason,
                    )

                # ==========================================
                # Case 3: Permanent Client / Schema Error (400, 404, 422)
                # ==========================================
                if response.status_code in NON_RETRYABLE_STATUS_CODES:
                    sanitized_body = response.text[:200].replace("\n", " ").strip()
                    logger.error(
                        "Non-retryable client error (HTTP %d): %s. Halting retries for this batch.",
                        response.status_code,
                        sanitized_body,
                    )
                    return BatchDeliveryResult(
                        success=False,
                        accepted_ids=[],
                        duplicate_ids=[],
                        rejected_ids=[],
                        status_code=response.status_code,
                        error_message=f"HTTP {response.status_code}: {sanitized_body}",
                    )

                # ==========================================
                # Case 4: Retryable Server Fault / Rate Limiting (408, 429, 5xx)
                # ==========================================
                if response.status_code in RETRYABLE_STATUS_CODES or response.status_code >= 500:
                    attempt += 1
                    if attempt > self.max_retries:
                        last_error_message = f"Exhausted {self.max_retries} retries on HTTP {response.status_code}"
                        break

                    delay = self._calculate_backoff_delay(attempt, response)
                    logger.warning(
                        "Backend responded with transient HTTP %d. Retrying attempt %d/%d in %.2fs...",
                        response.status_code,
                        attempt,
                        self.max_retries,
                        delay,
                    )
                    time.sleep(delay)
                    continue

                # Any other unclassified status code: treat as non-retryable failure
                logger.error("Unexpected response status HTTP %d. Spooling batch.", response.status_code)
                return BatchDeliveryResult(
                    success=False,
                    accepted_ids=[],
                    duplicate_ids=[],
                    rejected_ids=[],
                    status_code=response.status_code,
                    error_message=f"HTTP {response.status_code}",
                )

            except (requests.ConnectionError, requests.Timeout) as conn_err:
                attempt += 1
                clean_err_name = conn_err.__class__.__name__
                if attempt > self.max_retries:
                    last_error_message = f"{clean_err_name} after {self.max_retries} retries"
                    break

                delay = self._calculate_backoff_delay(attempt)
                logger.warning(
                    "Network error (%s) connecting to ingestion API. Retrying attempt %d/%d in %.2fs...",
                    clean_err_name,
                    attempt,
                    self.max_retries,
                    delay,
                )
                time.sleep(delay)

            except Exception as exc:
                logger.error("Unexpected exception during telemetry export: %s", exc, exc_info=True)
                return BatchDeliveryResult(
                    success=False,
                    accepted_ids=[],
                    duplicate_ids=[],
                    rejected_ids=[],
                    error_message=str(exc),
                )

        logger.error(
            "Telemetry delivery failed after %d retries: %s. Routing batch to local spool.",
            self.max_retries,
            last_error_message or "Unknown failure",
        )
        return BatchDeliveryResult(
            success=False,
            accepted_ids=[],
            duplicate_ids=[],
            rejected_ids=[],
            status_code=last_status_code,
            error_message=last_error_message,
        )

    def _parse_backend_acknowledgement(
        self,
        response: requests.Response,
        fallback_ids: List[str],
    ) -> Tuple[List[str], List[str], List[Tuple[str, str]]]:
        """Parse structured backend acknowledgement contract safely."""
        try:
            body = response.json()
            if isinstance(body, dict):
                accepted = [str(x) for x in body.get("accepted", [])]
                duplicates = [str(x) for x in body.get("duplicates", [])]
                rejected_raw = body.get("rejected", [])
                rejected: List[Tuple[str, str]] = []
                for r in rejected_raw:
                    if isinstance(r, dict):
                        rejected.append((str(r.get("sample_id", "")), str(r.get("reason", ""))))
                    else:
                        rejected.append((str(r), "rejected"))

                # If backend returns structured lists, return parsed results
                if accepted or duplicates or rejected:
                    return accepted, duplicates, rejected
        except Exception:
            pass

        # Default fallback for simple 200 OK responses: assume all submitted IDs accepted
        return list(fallback_ids), [], []

    def close(self) -> None:
        """Close requests session and underlying connection pools."""
        try:
            self.session.close()
        except Exception as exc:
            logger.debug("Error closing HTTP session: %s", exc)
