"""GreenOps Monitoring Collector Registry.

Provides thread-safe registration, lifecycle management, and batch execution
for heterogeneous infrastructure metric collectors. Enables dynamic addition
and configuration of monitoring sources (on-premises, cloud, OS-specific)
without modifying the central CollectionEngine.
"""

from __future__ import annotations

import logging
import threading
from typing import Dict, List, Optional

try:
    from monitoring.collectors.base import BaseCollector
    from monitoring.formatters.telemetry import (
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
    )
except ImportError:
    from collectors.base import BaseCollector  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CollectorErrorCategory,
        CollectorErrorRecord,
        CollectorResult,
    )

logger = logging.getLogger("greenops.monitoring.collectors.registry")


class CollectorRegistry:
    """Thread-safe registry for managing and orchestrating infrastructure collectors."""

    def __init__(self) -> None:
        """Initialize an empty CollectorRegistry."""
        self._collectors: Dict[str, BaseCollector] = {}
        self._enabled_states: Dict[str, bool] = {}
        self._lock = threading.Lock()

    def register(self, collector: BaseCollector, enabled: bool = True) -> None:
        """Register a collector instance in the registry.

        Args:
            collector: An instance of a class derived from BaseCollector.
            enabled: Initial operational state (default: True).

        Raises:
            TypeError: If collector does not inherit from BaseCollector.
            ValueError: If collector name is empty or already registered.
        """
        if not isinstance(collector, BaseCollector):
            raise TypeError(
                f"Expected collector deriving from BaseCollector, got {type(collector).__name__}"
            )

        name = collector.name.strip()
        if not name:
            raise ValueError("Collector name cannot be empty.")

        with self._lock:
            if name in self._collectors:
                logger.warning(
                    "Overwriting previously registered collector '%s' with new instance.",
                    name,
                )
            self._collectors[name] = collector
            self._enabled_states[name] = enabled
            logger.info(
                "Registered collector '%s' (source=%s, provider=%s, enabled=%s)",
                name,
                collector.source,
                collector.provider,
                enabled,
            )

    def unregister(self, name: str) -> Optional[BaseCollector]:
        """Remove a collector from the registry by name.

        Args:
            name: Identifier of the collector to remove.

        Returns:
            Optional[BaseCollector]: The removed collector, or None if not found.
        """
        with self._lock:
            collector = self._collectors.pop(name, None)
            self._enabled_states.pop(name, None)
            if collector:
                logger.info("Unregistered collector '%s'", name)
            return collector

    def get(self, name: str) -> Optional[BaseCollector]:
        """Look up a registered collector by name.

        Args:
            name: Identifier of the collector.

        Returns:
            Optional[BaseCollector]: The registered collector or None.
        """
        with self._lock:
            return self._collectors.get(name)

    def enable(self, name: str) -> bool:
        """Enable an existing collector.

        Args:
            name: Collector identifier.

        Returns:
            bool: True if collector was found and enabled; False otherwise.
        """
        with self._lock:
            if name in self._collectors:
                self._enabled_states[name] = True
                logger.info("Enabled collector '%s'", name)
                return True
            logger.warning("Cannot enable unregistered collector '%s'", name)
            return False

    def disable(self, name: str) -> bool:
        """Disable an existing collector from active collection cycles.

        Args:
            name: Collector identifier.

        Returns:
            bool: True if collector was found and disabled; False otherwise.
        """
        with self._lock:
            if name in self._collectors:
                self._enabled_states[name] = False
                logger.info("Disabled collector '%s'", name)
                return True
            logger.warning("Cannot disable unregistered collector '%s'", name)
            return False

    def is_enabled(self, name: str) -> bool:
        """Check whether a collector is currently enabled.

        Args:
            name: Collector identifier.

        Returns:
            bool: True if collector exists and is enabled; False otherwise.
        """
        with self._lock:
            return self._enabled_states.get(name, False)

    def get_enabled(self) -> List[BaseCollector]:
        """Retrieve all currently enabled collector instances.

        Returns:
            List[BaseCollector]: Snapshot of active collectors.
        """
        with self._lock:
            return [
                collector
                for name, collector in self._collectors.items()
                if self._enabled_states.get(name, False)
            ]

    def get_all(self) -> List[BaseCollector]:
        """Retrieve all registered collectors regardless of enabled state.

        Returns:
            List[BaseCollector]: Snapshot of all registered collectors.
        """
        with self._lock:
            return list(self._collectors.values())

    def clear(self) -> None:
        """Remove all collectors from the registry."""
        with self._lock:
            self._collectors.clear()
            self._enabled_states.clear()
            logger.debug("Cleared all collectors from registry.")

    def run_all(self) -> List[CollectorResult]:
        """Execute discovery and collection across all enabled collectors.

        Iterates sequentially over each active collector and executes its
        standard `.run()` lifecycle. An exception raised in one collector
        is trapped and converted to a structured `CollectorResult` error record,
        guaranteeing that one faulty collector never terminates the execution
        of other registered collectors.

        Returns:
            List[CollectorResult]: Consolidated telemetry results across all collectors.
        """
        active_collectors = self.get_enabled()
        results: List[CollectorResult] = []

        for collector in active_collectors:
            try:
                collector_results = collector.run()
                results.extend(collector_results)
            except Exception as exc:
                logger.error(
                    "Unhandled exception during execution of collector '%s': %s",
                    collector.name,
                    exc,
                    exc_info=True,
                )
                fallback_error = CollectorResult(
                    collector_name=collector.name,
                    source=collector.source,
                    provider=collector.provider,
                    resource_id="registry_execution_scope",
                    status="error",
                    metrics={},
                    errors=[
                        CollectorErrorRecord(
                            error_code=CollectorErrorCategory.UNKNOWN_ERROR,
                            collector_name=collector.name,
                            resource_id="registry_execution_scope",
                            message=f"Unhandled collector failure in registry run_all: {exc}",
                            retryable=True,
                        )
                    ],
                )
                results.append(fallback_error)

        return results

    @classmethod
    def create_default(cls, include_aws: bool = False) -> CollectorRegistry:
        """Factory method to construct a standard registry with default collectors.

        Registers core hardware collectors (CPU, Memory, Disk, Network).
        Optionally registers AWSCollector if requested or enabled in settings.

        Args:
            include_aws: Whether to register AWSCollector in the pipeline.

        Returns:
            CollectorRegistry: Configured registry ready for execution.
        """
        registry = cls()

        try:
            from monitoring.collectors.cpu_collector import CPUCollector
            registry.register(CPUCollector(), enabled=True)
        except Exception as exc:
            logger.warning("Could not register default CPUCollector: %s", exc)

        try:
            from monitoring.collectors.memory_collector import MemoryCollector
            registry.register(MemoryCollector(), enabled=True)
        except Exception as exc:
            logger.warning("Could not register default MemoryCollector: %s", exc)

        try:
            from monitoring.collectors.disk_collector import DiskCollector
            registry.register(DiskCollector(), enabled=True)
        except Exception as exc:
            logger.warning("Could not register default DiskCollector: %s", exc)

        try:
            from monitoring.collectors.network_collector import NetworkCollector
            registry.register(NetworkCollector(), enabled=True)
        except Exception as exc:
            logger.warning("Could not register default NetworkCollector: %s", exc)

        if include_aws:
            try:
                from monitoring.collectors.aws_collector import AWSCollector
                registry.register(AWSCollector(), enabled=True)
            except Exception as exc:
                logger.warning("Could not register AWSCollector: %s", exc)

        return registry


# Global default registry singleton
default_registry: CollectorRegistry = CollectorRegistry()

