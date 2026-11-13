"""GreenOps Prometheus HTTP/HTTPS Scraping Client.

Provides connection-pooled, streaming, and bounded metric scraping across remote
and local Prometheus / Node Exporter endpoints with strict credential sanitization.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple, Union

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from monitoring.config.settings import PrometheusTargetConfig
    from monitoring.formatters.telemetry import (
        CollectorErrorCategory,
        CollectorErrorRecord,
    )
except ImportError:
    from config.settings import PrometheusTargetConfig  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CollectorErrorCategory,
        CollectorErrorRecord,
    )

logger = logging.getLogger("greenops.monitoring.collectors.prometheus.client")

# Default 16 MB ceiling on exposition text payload to prevent memory denial-of-service
DEFAULT_MAX_RESPONSE_BYTES: int = 16 * 1024 * 1024


@dataclass(frozen=True)
class ScrapeResponse:
    """Encapsulates raw scrape response data and transport diagnostics."""

    status_code: int
    text: str
    latency_seconds: float
    headers: Dict[str, str]
    content_type: str
    content_length_bytes: int


class PrometheusScrapeClient:
    """Connection-pooled, resilient HTTP client specialized for scraping /metrics endpoints."""

    def __init__(
        self,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        pool_connections: int = 10,
        pool_maxsize: int = 20,
        session: Optional[requests.Session] = None,
    ) -> None:
        """Initialize scraper client with connection pooling and security thresholds."""
        self.max_response_bytes: int = max_response_bytes
        self._owns_session: bool = session is None

        if session is not None:
            self._session: requests.Session = session
        else:
            self._session = requests.Session()
            adapter = HTTPAdapter(
                pool_connections=pool_connections,
                pool_maxsize=pool_maxsize,
                max_retries=Retry(
                    total=0,  # Application-level fault containment manages retries
                    connect=0,
                    read=0,
                ),
            )
            self._session.mount("http://", adapter)
            self._session.mount("https://", adapter)

    def scrape(self, target: PrometheusTargetConfig) -> ScrapeResponse:
        """Scrape metrics from the specified target endpoint with bounded response size.

        Args:
            target: Target connection metadata and security configuration.

        Returns:
            ScrapeResponse: Extracted exposition payload and performance metrics.

        Raises:
            requests.exceptions.RequestException: On network, TLS, or HTTP protocol failures.
            ValueError: If response exceeds maximum allowed byte limit.
        """
        headers = {
            "Accept": "application/openmetrics-text; version=1.0.0, text/plain; version=0.0.4; q=0.5",
            "User-Agent": "GreenOps-Agent/1.0",
        }

        auth: Optional[Tuple[str, str]] = None
        if target.auth_token:
            headers["Authorization"] = f"Bearer {target.auth_token.get_secret_value()}"
        elif target.basic_auth:
            user, pass_secret = target.basic_auth
            auth = (user, pass_secret.get_secret_value())

        verify: Union[bool, str] = target.tls_ca_bundle if target.tls_ca_bundle else target.tls_verify

        start_time = time.perf_counter()

        response = self._session.get(
            target.url,
            headers=headers,
            auth=auth,
            timeout=target.timeout_seconds,
            verify=verify,
            stream=True,
        )

        try:
            # Check declared Content-Length header first if present
            content_length_header = response.headers.get("Content-Length")
            if content_length_header and content_length_header.isdigit():
                declared_len = int(content_length_header)
                if declared_len > self.max_response_bytes:
                    response.close()
                    raise ValueError(
                        f"Scrape response Content-Length ({declared_len} bytes) "
                        f"exceeds maximum allowed limit ({self.max_response_bytes} bytes)."
                    )

            # Stream chunks to enforce size limit dynamically
            chunks: list[bytes] = []
            total_bytes = 0
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    total_bytes += len(chunk)
                    if total_bytes > self.max_response_bytes:
                        response.close()
                        raise ValueError(
                            f"Scrape response body exceeded maximum limit ({self.max_response_bytes} bytes)."
                        )
                    chunks.append(chunk)

            latency = time.perf_counter() - start_time
            response.raise_for_status()

            if chunks:
                encoding = (
                    response.encoding
                    if isinstance(response.encoding, str) and response.encoding.strip()
                    else "utf-8"
                )
                body_text = b"".join(chunks).decode(encoding, errors="replace")
            elif isinstance(response.text, str):
                body_text = response.text
                total_bytes = len(body_text.encode("utf-8", errors="replace"))
            else:
                body_text = ""

            return ScrapeResponse(
                status_code=response.status_code,
                text=body_text,
                latency_seconds=latency,
                headers=dict(response.headers),
                content_type=response.headers.get("Content-Type", ""),
                content_length_bytes=total_bytes,
            )

        finally:
            response.close()

    def close(self) -> None:
        """Close the underlying HTTP session if owned by this client."""
        if self._owns_session:
            self._session.close()

