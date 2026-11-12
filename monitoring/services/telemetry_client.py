"""GreenOps Backend Telemetry Client.

Handles authenticated HTTP/HTTPS telemetry transmission to the GreenOps
backend with connection pooling, strict request timeouts, response validation,
credential sanitization, and resilient retry coordination.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

from monitoring.config.security import sanitize_headers, sanitize_url
from monitoring.config.settings import settings
from monitoring.formatters.telemetry import (
    CommonTelemetryPayload,
    SystemTelemetryPayload,
)
from monitoring.services.retry_manager import (
    NON_RETRYABLE_STATUS_CODES,
    RetryManager,
)

logger = logging.getLogger("greenops.monitoring.services.client")


@dataclass(frozen=True)
class DeliveryResponse:
    """Outcome summary of a telemetry transmission attempt."""

    success: bool
    status_code: Optional[int] = None
    response_data: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    retries_attempted: int = 0
    retryable: bool = False


class TelemetryClient:
    """Enterprise client for delivering telemetry batches to GreenOps API."""

    def __init__(
        self,
        backend_url: Optional[str] = None,
        api_key: Optional[str] = None,
        auth_type: Optional[str] = None,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
        backoff_base: Optional[float] = None,
        backoff_max: Optional[float] = None,
        retry_manager: Optional[RetryManager] = None,
    ) -> None:
        """Initialize the telemetry client with configurable endpoint and auth.

        Args:
            backend_url: Full URL of the backend ingestion endpoint.
            api_key: Secret API token or Bearer token for authentication.
            auth_type: 'api_key' (default) or 'bearer'.
            timeout: Request timeout in seconds.
            max_retries: Maximum transmission attempts for transient failures.
            backoff_base: Exponential backoff base interval in seconds.
            backoff_max: Maximum backoff ceiling in seconds.
            retry_manager: Optional custom RetryManager instance.
        """
        self.endpoint_url: str = (
            backend_url
            or settings.effective_backend_url
            or "http://localhost:8000/api/v1/telemetry"
        )
        self.auth_type: str = (auth_type or settings.auth_type).strip().lower()
        self.api_key: Optional[str] = api_key or settings.get_effective_api_key()
        self.timeout: float = float(timeout or settings.request_timeout or 10.0)

        # Retry management
        self.retry_manager: RetryManager = retry_manager or RetryManager(
            max_retries=max_retries or settings.max_retries or 3,
            backoff_base=backoff_base or settings.retry_backoff_base or 1.0,
            backoff_max=backoff_max or settings.retry_backoff_max or 60.0,
        )

        # Persistent connection-pooled session
        self.session: requests.Session = requests.Session()
        adapter = HTTPAdapter(pool_connections=10, pool_maxsize=20)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        # Configure session authentication headers
        self._configure_auth_headers()

    def _configure_auth_headers(self) -> None:
        """Mount standardized authentication and content headers onto session."""
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": f"GreenOps-Agent/{getattr(settings, 'agent_version', '1.0.0')}",
            }
        )
        if self.api_key:
            if self.auth_type == "bearer":
                self.session.headers["Authorization"] = f"Bearer {self.api_key}"
            else:
                header_name = getattr(settings, "auth_header_name", "X-API-Key")
                self.session.headers[header_name] = self.api_key

    def _serialize_payload(
        self,
        payload_or_batch: Union[
            SystemTelemetryPayload,
            CommonTelemetryPayload,
            Dict[str, Any],
            List[Any],
        ],
    ) -> List[Dict[str, Any]]:
        """Convert payload objects into serializable dictionary batches."""
        items: List[Any] = (
            payload_or_batch
            if isinstance(payload_or_batch, list)
            else [payload_or_batch]
        )
        serialized: List[Dict[str, Any]] = []

        for item in items:
            if isinstance(item, SystemTelemetryPayload):
                serialized.append(item.model_dump(mode="json"))
            elif isinstance(item, CommonTelemetryPayload):
                serialized.append(item.model_dump(mode="json"))
            elif hasattr(item, "model_dump"):
                serialized.append(item.model_dump(mode="json"))
            elif isinstance(item, dict):
                serialized.append(item)
            else:
                serialized.append({"data": str(item)})

        return serialized

    def send_telemetry(
        self,
        payload: Union[SystemTelemetryPayload, CommonTelemetryPayload, Dict[str, Any]],
    ) -> DeliveryResponse:
        """Transmit a single telemetry record to the backend."""
        return self.send_batch([payload])

    def send_batch(
        self,
        batch: Sequence[Union[SystemTelemetryPayload, CommonTelemetryPayload, Dict[str, Any]]],
    ) -> DeliveryResponse:
        """Transmit a batch of telemetry records with jittered exponential retries.

        Args:
            batch: List of telemetry snapshots to deliver.

        Returns:
            DeliveryResponse: Status outcome, response body, and retry diagnostics.
        """
        if not batch:
            return DeliveryResponse(success=True, error_message="Empty batch; skipped.")

        serialized_data = self._serialize_payload(list(batch))
        data_json = json.dumps(serialized_data)
        record_count = len(serialized_data)

        sanitized_target = sanitize_url(self.endpoint_url)
        logger.debug(
            "Transmitting %d telemetry records to %s...",
            record_count,
            sanitized_target,
        )

        attempts = 0
        last_error_message: Optional[str] = None
        last_status_code: Optional[int] = None

        while attempts <= self.retry_manager.max_retries:
            attempts += 1
            try:
                resp = self.session.post(
                    self.endpoint_url,
                    data=data_json,
                    timeout=self.timeout,
                )
                last_status_code = resp.status_code

                # Case 1: Delivery accepted
                if 200 <= resp.status_code < 300:
                    logger.info(
                        "Successfully delivered %d records to %s (HTTP %d, attempt %d)",
                        record_count,
                        sanitized_target,
                        resp.status_code,
                        attempts,
                    )
                    resp_data: Optional[Dict[str, Any]] = None
                    try:
                        resp_data = resp.json()
                    except Exception:
                        pass
                    return DeliveryResponse(
                        success=True,
                        status_code=resp.status_code,
                        response_data=resp_data,
                        retries_attempted=attempts - 1,
                    )

                # Case 2: Client or validation error (non-retryable)
                if resp.status_code in NON_RETRYABLE_STATUS_CODES:
                    last_error_message = (
                        f"Non-retryable backend client error HTTP {resp.status_code}: {resp.text[:200]}"
                    )
                    logger.warning(
                        "Aborting transmission of %d records: %s",
                        record_count,
                        last_error_message,
                    )
                    return DeliveryResponse(
                        success=False,
                        status_code=resp.status_code,
                        error_message=last_error_message,
                        retries_attempted=attempts - 1,
                        retryable=False,
                    )

                # Case 3: Transient error (retryable)
                retry_after = resp.headers.get("Retry-After")
                last_error_message = (
                    f"Transient backend error HTTP {resp.status_code}: {resp.text[:200]}"
                )

                if attempts <= self.retry_manager.max_retries:
                    wait_sec = self.retry_manager.compute_backoff(attempts, retry_after)
                    logger.warning(
                        "Transient delivery fault (HTTP %d). Retrying in %.2fs (attempt %d/%d)...",
                        resp.status_code,
                        wait_sec,
                        attempts,
                        self.retry_manager.max_retries,
                    )
                    time.sleep(wait_sec)
                else:
                    logger.error(
                        "Exceeded maximum retries (%d) for %d records: %s",
                        self.retry_manager.max_retries,
                        record_count,
                        last_error_message,
                    )

            except (requests.ConnectionError, requests.Timeout, requests.RequestException) as net_err:
                last_error_message = f"Network communication fault: {net_err}"
                if attempts <= self.retry_manager.max_retries:
                    wait_sec = self.retry_manager.compute_backoff(attempts)
                    logger.warning(
                        "Network connectivity fault. Retrying in %.2fs (attempt %d/%d)... Error: %s",
                        wait_sec,
                        attempts,
                        self.retry_manager.max_retries,
                        net_err,
                    )
                    time.sleep(wait_sec)
                else:
                    logger.error(
                        "Exceeded maximum retries (%d) on network fault: %s",
                        self.retry_manager.max_retries,
                        net_err,
                    )

        return DeliveryResponse(
            success=False,
            status_code=last_status_code,
            error_message=last_error_message,
            retries_attempted=attempts - 1,
            retryable=True,
        )

    def close(self) -> None:
        """Close connection pools."""
        self.session.close()

