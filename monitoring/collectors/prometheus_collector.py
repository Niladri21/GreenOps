"""GreenOps Prometheus & Node Exporter Infrastructure Collector.

Provides target lifecycle management, fault-isolated HTTP/HTTPS scraping, and
BaseCollector integration for remote and local Prometheus / Node Exporter endpoints.
Conforms strictly to Architecture 2 reliability standards.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlparse

import requests
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

try:
    from monitoring.collectors.base import BaseCollector
    from monitoring.collectors.prometheus.client import PrometheusScrapeClient, ScrapeResponse
    from monitoring.collectors.prometheus.mapper import MetricMappingResult, NodeExporterMapper
    from monitoring.collectors.prometheus.parser import PrometheusTextParser
    from monitoring.config.settings import PrometheusTargetConfig, settings
    from monitoring.formatters.telemetry import (
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )
except ImportError:
    from collectors.base import BaseCollector  # type: ignore[no-redef]
    from collectors.prometheus.client import (  # type: ignore[no-redef]
        PrometheusScrapeClient,
        ScrapeResponse,
    )
    from collectors.prometheus.mapper import (  # type: ignore[no-redef]
        MetricMappingResult,
        NodeExporterMapper,
    )
    from collectors.prometheus.parser import PrometheusTextParser  # type: ignore[no-redef]
    from config.settings import PrometheusTargetConfig, settings  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )

logger = logging.getLogger("greenops.monitoring.collectors.prometheus")

# Canonical scrape target specification alias
PrometheusTarget = PrometheusTargetConfig



class TargetState(BaseModel):
    """Runtime tracking state for an individual scrape target."""

    target_id: str
    last_scraped_at: Optional[datetime] = None
    last_scrape_status: Optional[str] = None
    scrape_count: int = 0
    failure_count: int = 0
    consecutive_failures: int = 0
    last_error: Optional[str] = None
    last_latency_seconds: Optional[float] = None
    last_response_bytes: Optional[int] = None


class PrometheusCollector(BaseCollector):
    """Prometheus & Node Exporter scraper conforming to BaseCollector.

    Features:
    - Multi-target registration and runtime isolation.
    - Dynamic target addition, removal, and state toggling.
    - Per-target DiscoveredResource lifecycle mapping.
    - Non-blocking fault containment: failure of one target does not halt others.
    - Safe credential protection: tokens and passwords are never logged or exposed.
    """

    def __init__(
        self,
        targets: Optional[List[PrometheusTarget]] = None,
        name: str = "PrometheusCollector",
        session: Optional[requests.Session] = None,
        scrape_client: Optional[PrometheusScrapeClient] = None,
        mapper: Optional[NodeExporterMapper] = None,
    ) -> None:
        """Initialize PrometheusCollector with targets, scrape client, and metric mapper."""
        super().__init__(name=name, source="remote", provider="prometheus")
        self._targets: Dict[str, PrometheusTarget] = {}
        self._target_states: Dict[str, TargetState] = {}
        self._last_mapped_results: Dict[str, MetricMappingResult] = {}
        self._lock: threading.RLock = threading.RLock()
        self.scrape_client: PrometheusScrapeClient = scrape_client or PrometheusScrapeClient(
            session=session
        )
        self.mapper: NodeExporterMapper = mapper or NodeExporterMapper()

        if targets:
            for target in targets:
                self.add_target(target)

    # ==========================================
    # Target Lifecycle Management
    # ==========================================

    def add_target(self, target: PrometheusTarget) -> None:
        """Register or update a scrape target."""
        with self._lock:
            self._targets[target.target_id] = target
            if target.target_id not in self._target_states:
                self._target_states[target.target_id] = TargetState(target_id=target.target_id)
            self.logger.info(
                "Registered Prometheus target [%s] -> %s (enabled=%s)",
                target.target_id,
                target.sanitized_url,
                target.enabled,
            )

    def remove_target(self, target_id: str) -> bool:
        """Remove a scrape target by ID."""
        with self._lock:
            target = self._targets.pop(target_id, None)
            self._target_states.pop(target_id, None)
            if target:
                self.logger.info("Removed Prometheus target [%s]", target_id)
                return True
            return False

    def get_target(self, target_id: str) -> Optional[PrometheusTarget]:
        """Retrieve a registered target configuration."""
        with self._lock:
            return self._targets.get(target_id)

    def list_targets(self) -> List[PrometheusTarget]:
        """Return a snapshot list of all registered scrape targets."""
        with self._lock:
            return list(self._targets.values())

    def enable_target(self, target_id: str) -> bool:
        """Enable an existing scrape target."""
        with self._lock:
            target = self._targets.get(target_id)
            if target is None:
                return False
            if not target.enabled:
                self._targets[target_id] = target.model_copy(update={"enabled": True})
                self.logger.info("Enabled Prometheus target [%s]", target_id)
            return True

    def disable_target(self, target_id: str) -> bool:
        """Disable an existing scrape target without removing it."""
        with self._lock:
            target = self._targets.get(target_id)
            if target is None:
                return False
            if target.enabled:
                self._targets[target_id] = target.model_copy(update={"enabled": False})
                self.logger.info("Disabled Prometheus target [%s]", target_id)
            return True

    def get_target_state(self, target_id: str) -> Optional[TargetState]:
        """Retrieve runtime status and health metrics for a target."""
        with self._lock:
            state = self._target_states.get(target_id)
            return state.model_copy() if state else None

    def get_last_mapped_result(self, target_id: str) -> Optional[MetricMappingResult]:
        """Retrieve the latest structured hardware models mapped from target scrape."""
        with self._lock:
            return self._last_mapped_results.get(target_id)

    # ==========================================
    # BaseCollector Lifecycle: Discovery & Scrape
    # ==========================================

    def discover(self) -> List[DiscoveredResource]:
        """Discover all active and enabled Prometheus scrape targets.

        Returns:
            List[DiscoveredResource]: Active targets represented as DiscoveredResource models.
        """
        resources: List[DiscoveredResource] = []
        with self._lock:
            for target in self._targets.values():
                if target.enabled:
                    resources.append(target.to_discovered_resource())
                else:
                    self.logger.debug(
                        "Skipping disabled Prometheus target [%s] during discovery.",
                        target.target_id,
                    )
        return resources

    def scrape_target(self, target: PrometheusTarget) -> Tuple[int, str, float]:
        """Execute HTTP/HTTPS GET request against the target metrics endpoint.

        Args:
            target: The scrape target specification.

        Returns:
            Tuple[int, str, float]: (HTTP status code, response body text, latency in seconds).

        Raises:
            requests.exceptions.RequestException: On network or transport failures.
            ValueError: If the response exceeds maximum allowed byte limit.
        """
        response: ScrapeResponse = self.scrape_client.scrape(target)
        return response.status_code, response.text, response.latency_seconds

    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> CollectorResult:
        """Harvest metrics from a specific target or the first discovered target.

        Args:
            resource: Target DiscoveredResource. If None, targets the first enabled target.

        Returns:
            CollectorResult: Structured result enclosing metrics or categorized error record.
        """
        now = datetime.now(timezone.utc)

        target_id: Optional[str] = resource.resource_id if resource else None
        target: Optional[PrometheusTarget] = None

        with self._lock:
            if target_id:
                target = self._targets.get(target_id)
            elif self._targets:
                # Fallback to first enabled target if no resource explicitly passed
                for candidate in self._targets.values():
                    if candidate.enabled:
                        target = candidate
                        target_id = candidate.target_id
                        break

        if not target or not target_id:
            err = CollectorErrorRecord(
                error_code=CollectorErrorCategory.CONFIGURATION_ERROR,
                collector_name=self.name,
                resource_id=target_id or "unknown",
                message=f"No active scrape target configuration found for resource '{target_id}'.",
                retryable=False,
            )
            return CollectorResult(
                collector_name=self.name,
                source=self.source,
                provider=self.provider,
                resource_id=target_id or "unknown",
                collected_at=now,
                status="error",
                metrics={},
                errors=[err],
            )

        if not target.enabled:
            return CollectorResult(
                collector_name=self.name,
                source=target.source,
                provider=target.provider,
                resource_id=target.target_id,
                collected_at=now,
                status="skipped",
                metrics={},
                errors=[],
            )

        # Execute scrape with fault containment
        try:
            status_code, body, latency = self.scrape_target(target)

            # Update target runtime state
            with self._lock:
                state = self._target_states.get(target.target_id)
                if state:
                    state.last_scraped_at = now
                    state.last_scrape_status = "success"
                    state.scrape_count += 1
                    state.consecutive_failures = 0
                    state.last_latency_seconds = latency
                    state.last_response_bytes = len(body)
                    state.last_error = None

            self.logger.debug(
                "Successfully scraped Prometheus target [%s] (%d bytes in %.3fs)",
                target.target_id,
                len(body),
                latency,
            )

            # Parse exposition text and map to canonical GreenOps telemetry
            parsed_metric_families = PrometheusTextParser.parse(body)
            mapped_result = self.mapper.map_metrics(target, parsed_metric_families, now)

            with self._lock:
                self._last_mapped_results[target.target_id] = mapped_result

            payload: Dict[str, Any] = {
                "raw_text_length": len(body),
                "http_status": status_code,
                "scrape_latency_seconds": latency,
                "target_url": target.sanitized_url,
                "provider": target.provider,
            }
            # Merge computed canonical metrics
            payload.update(mapped_result.canonical_metrics)

            # Store serialized models if present
            if mapped_result.cpu:
                payload["cpu"] = mapped_result.cpu.model_dump()
            if mapped_result.memory:
                payload["memory"] = mapped_result.memory.model_dump()
            if mapped_result.disk:
                payload["disk"] = mapped_result.disk.model_dump()
            if mapped_result.network:
                payload["network"] = mapped_result.network.model_dump()
            if mapped_result.hardware:
                payload["hardware"] = mapped_result.hardware.model_dump()

            return CollectorResult(
                collector_name=self.name,
                source=target.source,
                provider=target.provider,
                resource_id=target.target_id,
                collected_at=now,
                status="success",
                metrics=payload,
                errors=[],
            )

        except requests.exceptions.ConnectTimeout as exc:
            return self._handle_scrape_error(
                target,
                CollectorErrorCategory.TIMEOUT_ERROR,
                f"Connection timeout scraping target {target.sanitized_url}: {exc}",
                now,
            )
        except requests.exceptions.ReadTimeout as exc:
            return self._handle_scrape_error(
                target,
                CollectorErrorCategory.TIMEOUT_ERROR,
                f"Read timeout scraping target {target.sanitized_url}: {exc}",
                now,
            )
        except requests.exceptions.SSLError as exc:
            return self._handle_scrape_error(
                target,
                CollectorErrorCategory.CONNECTION_ERROR,
                f"TLS/SSL validation failure for {target.sanitized_url}: {exc}",
                now,
                retryable=False,
            )
        except requests.exceptions.ConnectionError as exc:
            return self._handle_scrape_error(
                target,
                CollectorErrorCategory.CONNECTION_ERROR,
                f"Connection refused or network unreachable for {target.sanitized_url}: {exc}",
                now,
            )
        except requests.exceptions.HTTPError as exc:
            code = exc.response.status_code if exc.response is not None else 0
            cat = (
                CollectorErrorCategory.AUTHENTICATION_ERROR
                if code in (401, 403)
                else CollectorErrorCategory.COLLECTION_ERROR
            )
            return self._handle_scrape_error(
                target,
                cat,
                f"HTTP {code} error scraping {target.sanitized_url}",
                now,
                retryable=(code >= 500 or code == 429),
            )
        except Exception as exc:
            return self._handle_scrape_error(
                target,
                CollectorErrorCategory.UNKNOWN_ERROR,
                f"Unexpected error scraping {target.sanitized_url}: {exc}",
                now,
            )

    def _handle_scrape_error(
        self,
        target: PrometheusTarget,
        category: CollectorErrorCategory,
        message: str,
        collected_at: datetime,
        retryable: bool = True,
    ) -> CollectorResult:
        """Isolate scrape failure, update target health state, and emit a structured CollectorResult."""
        with self._lock:
            state = self._target_states.get(target.target_id)
            if state:
                state.last_scraped_at = collected_at
                state.last_scrape_status = "error"
                state.failure_count += 1
                state.consecutive_failures += 1
                state.last_error = message

        self.logger.warning("Scrape failure for target [%s]: %s", target.target_id, message)

        error_record = CollectorErrorRecord(
            error_code=category,
            collector_name=self.name,
            resource_id=target.target_id,
            message=message,
            retryable=retryable,
            timestamp=collected_at,
        )

        return CollectorResult(
            collector_name=self.name,
            source=target.source,
            provider=target.provider,
            resource_id=target.target_id,
            collected_at=collected_at,
            status="error",
            metrics={},
            errors=[error_record],
        )

