"""GreenOps Monitoring Collector Base Module.

Defines the abstract interface for all metric collectors and provides resilient
exception-handling wrappers to intercept OS permission barriers, psutil runtime errors,
and missing hardware sensors, preventing daemon disruption.
"""

from __future__ import annotations

import functools
import logging
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Optional, TypeVar

import psutil

logger = logging.getLogger("greenops.monitoring.collectors")

T = TypeVar("T")


def safe_collector(
    fallback_factory: Optional[Callable[[], Optional[Any]]] = None,
) -> Callable[[Callable[..., Optional[T]]], Callable[..., Optional[T]]]:
    """Decorator ensuring collectors never raise unhandled OS or sensor exceptions."""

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
    """Abstract Base Class for hardware metric collectors."""

    def __init__(self, name: Optional[str] = None) -> None:
        self.name: str = name or self.__class__.__name__

    @abstractmethod
    def collect(self) -> Optional[Dict[str, Any]]:
        """Collect and return normalized hardware metrics as a dictionary."""
        raise NotImplementedError("Collectors must implement the collect() method.")

