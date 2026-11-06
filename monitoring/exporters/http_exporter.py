"""GreenOps Monitoring HTTP Telemetry Exporter.

Transmits telemetry batches to the centralized GreenOps ingestion API over HTTP/S
with automatic retries, exponential backoff, and connection pooling.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from monitoring.config.settings import settings
from monitoring.exporters.base import BaseExporter
from monitoring.formatters.telemetry import SystemTelemetryPayload

logger = logging.getLogger("greenops.monitoring.exporters.http")


class HTTPExporter(BaseExporter):
    """HTTP/HTTPS batch exporter with resilient connection retry strategies."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_factor: float = 0.5,
    ) -> None:
        self.api_url: str = api_url or settings.backend_api_url
        self.api_key: Optional[str] = api_key or settings.backend_api_key
        self.timeout: float = timeout

        self.session: requests.Session = requests.Session()

        retry_strategy = Retry(
            total=max_retries,
            backoff_factor=backoff_factor,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["POST"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "User-Agent": "GreenOps-Monitoring-Agent/1.0",
            }
        )
        if self.api_key:
            self.session.headers.update(
                {
                    "Authorization": f"Bearer {self.api_key}",
                    "X-API-Key": self.api_key,
                }
            )

    def export(self, batch: List[SystemTelemetryPayload]) -> bool:
        if not batch:
            return True

        payload_data: List[Dict[str, Any]] = [
            payload.model_dump(mode="json") for payload in batch
        ]

        try:
            response = self.session.post(
                self.api_url,
                json=payload_data,
                timeout=self.timeout,
            )

            if 200 <= response.status_code < 300:
                logger.debug(
                    "Successfully exported batch of %d telemetry records to %s",
                    len(batch),
                    self.api_url,
                )
                return True

            logger.warning(
                "Backend ingest rejected telemetry batch (%d items). HTTP %d: %s",
                len(batch),
                response.status_code,
                response.text[:200],
            )
            return False

        except requests.RequestException as exc:
            logger.error(
                "Failed to export telemetry batch to %s after exhausting retries: %s",
                self.api_url,
                exc,
            )
            return False

    def close(self) -> None:
        self.session.close()

