"""GreenOps Monitoring Collector Base Module.

Defines the abstract BaseCollector contract establishing standardized interfaces for:
1. Resource Discovery (discover)
2. Metric Extraction (collect)
3. Schema Validation (validate)
4. Batch Workflow Coordination (run)
5. Structured Error Categorization and Non-Breaking Partial Failures
"""

from __future__ import annotations

import functools
import logging
import platform
import sys
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar, Union

import psutil
from pydantic import BaseModel, ValidationError

try:
    from monitoring.config.settings import settings
    from monitoring.formatters.telemetry import (
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )
except ImportError:
    from config.settings import settings  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
        DiscoveredResource,
    )

logger = logging.getLogger("greenops.monitoring.collectors")

T = TypeVar("T")


def safe_collector(
    fallback_factory: Optional[Callable[[], Optional[Any]]] = None,
) -> Callable[[Callable[..., Optional[T]]], Callable[..., Optional[T]]]:
    """Decorator ensuring hardware sensors intercept OS permission barriers and psutil errors."""

    def decorator(func: Callable[..., Optional[T]]) -> Callable[..., Optional[T]]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Optional[T]:
            try:
                return func(*args, **kwargs)
            except (
                psutil.AccessDenied,
                PermissionError,
            ) as exc:
                logger.warning(
                    "Insufficient permissions accessing hardware sensor in %s: %s",
                    func.__qualname__,
                    exc,
                )
            except (
                psutil.NoSuchProcess,
                psutil.ZombieProcess,
                FileNotFoundError,
            ) as exc:
                logger.warning(
                    "Hardware sensor or filesystem path unavailable in %s: %s",
                    func.__qualname__,
                    exc,
                )
            except psutil.Error as exc:
                logger.warning(
                    "psutil operational error in %s: %s",
                    func.__qualname__,
                    exc,
                )
            except Exception as exc:
                logger.error(
                    "Unexpected telemetry extraction fault in %s: %s",
                    func.__qualname__,
                    exc,
                    exc_info=True,
                )

            if fallback_factory is not None:
                return fallback_factory()
            return None

        return wrapper

    return decorator


class BaseCollector(ABC):
    """Abstract Base Class establishing common contracts for all GreenOps collectors."""

    def __init__(
        self,
        name: Optional[str] = None,
        source: str = "on_prem",
        provider: str = "local",
        schema_model: Optional[type[BaseModel]] = None,
    ) -> None:
        """Initialize base collector metadata and logging channels.

        Args:
            name: Human-readable identifier for this collector.
            source: Infrastructure tier ('on_prem' or 'cloud').
            provider: Platform provider ('local', 'aws', 'azure', 'gcp').
            schema_model: Optional Pydantic model class for metric validation.
        """
        self.name: str = name or self.__class__.__name__
        self.source: str = source
        self.provider: str = provider
        self.schema_model: Optional[type[BaseModel]] = schema_model
        self.logger: logging.Logger = logging.getLogger(f"greenops.monitoring.collectors.{self.name}")

    def discover(self) -> List[DiscoveredResource]:
        """Discover target infrastructure resources to be monitored.

        Default Implementation:
            Provides resilient local on-premises host discovery with persistent
            hardware UUID resolution. Cloud collectors override this to discover
            cloud instances (e.g. AWS EC2).

        Returns:
            List[DiscoveredResource]: Discovered monitoring targets.
        """
        try:
            server_id = settings.get_or_create_server_id()
            hostname = platform.node().strip() or "localhost"
            os_family = "windows" if sys.platform.startswith("win") else "linux"

            resource = DiscoveredResource(
                resource_id=server_id,
                resource_type="physical_server",
                source=self.source,
                provider=self.provider,
                resource_name=hostname,
                hostname=hostname,
                region=None,
                environment="onpremises",
                operating_system=os_family,
                status="healthy",
                metadata={"platform": platform.platform()},
            )
            return [resource]
        except Exception as exc:
            self.logger.error("Resource discovery failed in %s: %s", self.name, exc, exc_info=True)
            return []

    @abstractmethod
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Union[CollectorResult, Optional[Dict[str, Any]]]:
        """Extract infrastructure telemetry metrics for a discovered resource.

        Args:
            resource: Target infrastructure resource. If None, targets local host.

        Returns:
            Union[CollectorResult, Optional[Dict[str, Any]]]: Standardized CollectorResult
            or legacy raw metric dictionary.
        """
        raise NotImplementedError("Collectors must implement the collect() method.")

    def validate(
        self,
        metrics: Dict[str, Any],
        resource_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[CollectorErrorRecord]]:
        """Validate metric dictionary against the configured Pydantic telemetry schema.

        Args:
            metrics: Raw or extracted metric dictionary.
            resource_id: Identifier of the target resource.

        Returns:
            Tuple[Dict[str, Any], List[CollectorErrorRecord]]: Validated metrics dictionary
            and any validation error records encountered.
        """
        if not self.schema_model:
            return metrics, []

        try:
            validated = self.schema_model(**metrics)
            return validated.model_dump(), []
        except ValidationError as val_err:
            error_record = CollectorErrorRecord(
                error_code=CollectorErrorCategory.VALIDATION_ERROR,
                collector_name=self.name,
                resource_id=resource_id,
                message=f"Telemetry schema validation failed: {val_err}",
                retryable=False,
            )
            self.logger.warning(
                "Metric validation failure on resource %s: %s",
                resource_id,
                val_err,
            )
            return {}, [error_record]

    def create_error_result(
        self,
        resource_id: str,
        error_code: CollectorErrorCategory,
        message: str,
        retryable: bool = False,
    ) -> CollectorResult:
        """Helper to generate a structured failure CollectorResult envelope."""
        error_record = CollectorErrorRecord(
            error_code=error_code,
            collector_name=self.name,
            resource_id=resource_id,
            message=message,
            retryable=retryable,
        )
        return CollectorResult(
            collector_name=self.name,
            source=self.source,
            provider=self.provider,
            resource_id=resource_id,
            status="error",
            metrics={},
            errors=[error_record],
        )

    def run(self) -> List[CollectorResult]:
        """Execute the complete collector lifecycle: discovery -> collection -> validation.

        Guarantees:
        - Discovery failure is captured and reported without raising exceptions.
        - One failing resource never halts collection for remaining resources.
        - Standardized CollectorResult envelopes are emitted for every target.

        Returns:
            List[CollectorResult]: Results for all discovered monitoring targets.
        """
        results: List[CollectorResult] = []

        try:
            resources = self.discover()
        except Exception as disc_exc:
            self.logger.error("Unexpected discovery exception in %s: %s", self.name, disc_exc, exc_info=True)
            results.append(
                self.create_error_result(
                    resource_id="discovery_phase",
                    error_code=CollectorErrorCategory.DISCOVERY_ERROR,
                    message=f"Discovery exception: {disc_exc}",
                )
            )
            return results

        if not resources:
            self.logger.debug("No resources discovered by %s.", self.name)
            return results

        for res in resources:
            try:
                raw_or_result = self.collect(resource=res)

                # If collector already emits a standardized CollectorResult
                if isinstance(raw_or_result, CollectorResult):
                    validated_metrics, val_errors = self.validate(
                        raw_or_result.metrics,
                        resource_id=res.resource_id,
                    )
                    final_errors = list(raw_or_result.errors) + val_errors
                    status = "error" if val_errors and not validated_metrics else raw_or_result.status
                    result = CollectorResult(
                        collector_name=raw_or_result.collector_name,
                        source=raw_or_result.source,
                        provider=raw_or_result.provider,
                        resource_id=raw_or_result.resource_id,
                        collected_at=raw_or_result.collected_at,
                        status=status,
                        metrics=validated_metrics,
                        errors=final_errors,
                    )
                    results.append(result)

                # Legacy dictionary response
                elif isinstance(raw_or_result, dict):
                    validated_metrics, val_errors = self.validate(
                        raw_or_result,
                        resource_id=res.resource_id,
                    )
                    status = "error" if val_errors and not validated_metrics else "success"
                    result = CollectorResult(
                        collector_name=self.name,
                        source=self.source,
                        provider=self.provider,
                        resource_id=res.resource_id,
                        status=status,
                        metrics=validated_metrics,
                        errors=val_errors,
                    )
                    results.append(result)

                # Sensor absence or collector returned None
                else:
                    err = CollectorErrorRecord(
                        error_code=CollectorErrorCategory.RESOURCE_UNAVAILABLE,
                        collector_name=self.name,
                        resource_id=res.resource_id,
                        message="Collector returned empty telemetry (sensor unavailable or access denied).",
                        retryable=True,
                    )
                    results.append(
                        CollectorResult(
                            collector_name=self.name,
                            source=self.source,
                            provider=self.provider,
                            resource_id=res.resource_id,
                            status="error",
                            metrics={},
                            errors=[err],
                        )
                    )

            except Exception as coll_exc:
                self.logger.error(
                    "Extraction failure on resource %s in %s: %s",
                    res.resource_id,
                    self.name,
                    coll_exc,
                    exc_info=True,
                )
                results.append(
                    self.create_error_result(
                        resource_id=res.resource_id,
                        error_code=CollectorErrorCategory.COLLECTION_ERROR,
                        message=f"Collection failure: {coll_exc}",
                        retryable=True,
                    )
                )

        return results
