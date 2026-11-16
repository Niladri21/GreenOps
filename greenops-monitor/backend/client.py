"""GreenOps Monitor Central Backend REST Client Module."""

from __future__ import annotations

import logging
from typing import List, Optional, Union

import requests

try:
    from .authentication import get_auth_headers
    from .retry import RetryManager
    from core.models import TelemetryPayload
except ImportError:
    from backend.authentication import get_auth_headers  # type: ignore
    from backend.retry import RetryManager  # type: ignore
    from core.models import TelemetryPayload  # type: ignore

logger = logging.getLogger("greenops.monitor.backend.client")


class BackendClient:
    """HTTP REST client for transmitting telemetry measurements to GreenOps Central Backend.
    
    Adheres strictly to the architectural boundary: never communicates with PostgreSQL
    directly, only via authorized REST API endpoints.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: float = 10.0,
        max_retries: int = 5,
    ) -> None:
        self.base_url = base_url.rstrip("/") if base_url and base_url.strip() else None
        self.api_key = api_key
        self.timeout = timeout
        self.retry_manager = RetryManager(max_retries=max_retries)
        self.session = requests.Session()

    @property
    def is_configured(self) -> bool:
        """Return True if backend URL is provided."""
        return self.base_url is not None

    def check_health(self) -> bool:
        """Probe central backend health endpoint.

        Returns:
            bool: True if backend responds with HTTP 200, False otherwise.
        """
        if not self.is_configured:
            return False

        url = f"{self.base_url}/api/v1/monitoring/health"
        headers = get_auth_headers(self.api_key)
        try:
            resp = self.session.get(url, headers=headers, timeout=self.timeout)
            if resp.status_code == 200:
                return True
            # Fallback to root /health
            resp_root = self.session.get(f"{self.base_url}/health", headers=headers, timeout=self.timeout)
            return resp_root.status_code == 200
        except Exception as exc:
            logger.debug(f"Backend health probe failed: {exc}")
            return False

    def send_payload(self, payload: TelemetryPayload) -> bool:
        """Transmit a single telemetry measurement event.

        Args:
            payload: TelemetryPayload instance.

        Returns:
            bool: True if accepted by backend (200/201/202), False otherwise.
        """
        return self.send_batch([payload])

    def send_batch(self, payloads: List[TelemetryPayload]) -> bool:
        """Transmit a batch of telemetry measurements with retries and exponential backoff.

        Args:
            payloads: Collection of TelemetryPayload items.

        Returns:
            bool: True if batch is successfully delivered and acknowledged by the backend.
        """
        if not payloads:
            return True

        if not self.is_configured:
            logger.debug("Backend URL not configured; telemetry will be queued locally.")
            return False

        url = f"{self.base_url}/api/v1/monitoring/metrics"
        headers = get_auth_headers(self.api_key)
        
        # Serialize payloads into clean JSON dict list
        body = [p.model_dump(mode="json") for p in payloads]

        for attempt in range(self.retry_manager.max_retries + 1):
            try:
                response = self.session.post(
                    url,
                    json=body,
                    headers=headers,
                    timeout=self.timeout,
                )

                if response.status_code in {200, 201, 202}:
                    logger.debug(f"Successfully transmitted {len(payloads)} metric samples to backend.")
                    return True

                if not self.retry_manager.is_retryable_status(response.status_code):
                    logger.error(
                        f"Non-retryable backend client error HTTP {response.status_code}: {response.text}"
                    )
                    return False

                logger.warning(
                    f"Transient HTTP {response.status_code} from backend (attempt {attempt + 1}/{self.retry_manager.max_retries + 1})."
                )
            except (requests.ConnectionError, requests.Timeout) as net_err:
                logger.warning(
                    f"Network communication failure (attempt {attempt + 1}/{self.retry_manager.max_retries + 1}): {net_err}"
                )
            except Exception as unk_err:
                logger.error(f"Unexpected transmission error: {unk_err}", exc_info=True)
                return False

            if attempt < self.retry_manager.max_retries:
                self.retry_manager.sleep_backoff(attempt)

        logger.error(f"Exhausted all {self.retry_manager.max_retries + 1} transmission attempts for metric batch.")
        return False

    def close(self) -> None:
        """Close internal HTTP session."""
        self.session.close()
