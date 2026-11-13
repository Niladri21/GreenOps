"""GreenOps Prometheus Monotonic Counter State Manager.

Tracks previous observations, computes precise time-rate derivatives (Δvalue / Δt),
detects counter resets and host restarts, and enforces bounded memory retention.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("greenops.monitoring.collectors.prometheus.state")

# Maximum series tracked per target before forced eviction
DEFAULT_MAX_SERIES_PER_TARGET: int = 10000
# Retention ceiling in seconds (1 hour) for unobserved series
DEFAULT_STALE_RETENTION_SECONDS: float = 3600.0


@dataclass
class SeriesObservation:
    """Historical sample state for an individual metric dimension series."""

    value: float
    timestamp: float
    last_seen_at: float


class CounterStateManager:
    """Thread-safe historical counter tracker and rate calculator with target isolation."""

    def __init__(
        self,
        max_series_per_target: int = DEFAULT_MAX_SERIES_PER_TARGET,
        stale_retention_seconds: float = DEFAULT_STALE_RETENTION_SECONDS,
    ) -> None:
        """Initialize state manager with series limits and retention policies."""
        self.max_series_per_target: int = max_series_per_target
        self.stale_retention_seconds: float = stale_retention_seconds
        # Target ID -> (Metric Name, Frozen Label Pairs) -> SeriesObservation
        self._target_states: Dict[str, Dict[Tuple[str, Tuple[Tuple[str, str], ...]], SeriesObservation]] = {}
        self._lock: threading.RLock = threading.RLock()

    @staticmethod
    def _freeze_labels(labels: Dict[str, str]) -> Tuple[Tuple[str, str], ...]:
        """Convert a label dictionary into an immutable, sorted tuple of key-value pairs."""
        return tuple(sorted(labels.items()))

    def calculate_rate(
        self,
        target_id: str,
        metric_name: str,
        labels: Dict[str, str],
        current_value: float,
        current_timestamp: float,
    ) -> Optional[float]:
        """Compute the per-second rate of change (Δvalue / Δt) for a monotonic counter.

        Behavior:
        - If current_value is NaN or Inf, returns None.
        - First observation returns None (rate is mathematically undefined without baseline).
        - If current_value < previous_value, counter reset is detected: returns None without
          emitting false negative or massive positive spikes.
        - If Δt <= 0, returns None.
        - Updates internal baseline upon every observation.

        Args:
            target_id: Scrape target identifier.
            metric_name: Name of the counter metric (e.g. 'node_cpu_seconds_total').
            labels: Dimension label set.
            current_value: Current counter reading.
            current_timestamp: UTC or epoch timestamp of the current observation.

        Returns:
            Optional[float]: Computed rate in units/second, or None if undefined/reset.
        """
        if math.isnan(current_value) or math.isinf(current_value):
            return None

        frozen_labels = self._freeze_labels(labels)
        key = (metric_name, frozen_labels)
        now_wall = time.time()

        with self._lock:
            target_cache = self._target_states.setdefault(target_id, {})

            prev_obs = target_cache.get(key)
            if prev_obs is None:
                # First observation: establish baseline, rate is undefined
                self._check_capacity_and_evict(target_id)
                target_cache[key] = SeriesObservation(
                    value=current_value,
                    timestamp=current_timestamp,
                    last_seen_at=now_wall,
                )
                return None

            dt = current_timestamp - prev_obs.timestamp
            dv = current_value - prev_obs.value

            # Update observation state with latest sample
            prev_obs.value = current_value
            prev_obs.timestamp = current_timestamp
            prev_obs.last_seen_at = now_wall

            if dt <= 0.0:
                logger.debug(
                    "Non-positive delta time (dt=%.4f) for [%s] %s %s. Skipping rate calculation.",
                    dt,
                    target_id,
                    metric_name,
                    labels,
                )
                return None

            if dv < 0.0:
                # Counter reset / host reboot detected
                logger.debug(
                    "Counter reset detected for [%s] %s %s: prev=%.3f, curr=%.3f. Resetting baseline.",
                    target_id,
                    metric_name,
                    labels,
                    prev_obs.value,
                    current_value,
                )
                return None

            return dv / dt

    def calculate_delta(
        self,
        target_id: str,
        metric_name: str,
        labels: Dict[str, str],
        current_value: float,
        current_timestamp: float,
    ) -> Optional[float]:
        """Compute absolute delta (current - previous) without time normalization."""
        if math.isnan(current_value) or math.isinf(current_value):
            return None

        frozen_labels = self._freeze_labels(labels)
        key = (metric_name, frozen_labels)
        now_wall = time.time()

        with self._lock:
            target_cache = self._target_states.setdefault(target_id, {})
            prev_obs = target_cache.get(key)
            if prev_obs is None:
                self._check_capacity_and_evict(target_id)
                target_cache[key] = SeriesObservation(
                    value=current_value,
                    timestamp=current_timestamp,
                    last_seen_at=now_wall,
                )
                return None

            dv = current_value - prev_obs.value
            prev_obs.value = current_value
            prev_obs.timestamp = current_timestamp
            prev_obs.last_seen_at = now_wall

            return dv if dv >= 0.0 else None

    def purge_stale_series(
        self,
        target_id: Optional[str] = None,
        current_time: Optional[float] = None,
    ) -> int:
        """Purge series that have not been observed within stale_retention_seconds.

        Args:
            target_id: Specific target to clean, or None to clean all targets.
            current_time: Epoch timestamp to evaluate against.

        Returns:
            int: Total number of stale series evicted.
        """
        now = current_time if current_time is not None else time.time()
        evicted = 0

        with self._lock:
            targets_to_check = [target_id] if target_id else list(self._target_states.keys())
            for t_id in targets_to_check:
                cache = self._target_states.get(t_id)
                if not cache:
                    continue

                expired_keys = [
                    k for k, obs in cache.items()
                    if (now - obs.last_seen_at) > self.stale_retention_seconds
                ]
                for k in expired_keys:
                    del cache[k]
                    evicted += 1

                if not cache and t_id != target_id:
                    # Clean up empty target container
                    self._target_states.pop(t_id, None)

        return evicted

    def reset_target(self, target_id: str) -> None:
        """Clear all historical state for a specific target (e.g. after deletion or restart)."""
        with self._lock:
            self._target_states.pop(target_id, None)

    def get_series_count(self, target_id: Optional[str] = None) -> int:
        """Return total active series tracked for a target or across all targets."""
        with self._lock:
            if target_id:
                return len(self._target_states.get(target_id, {}))
            return sum(len(c) for c in self._target_states.values())

    def _check_capacity_and_evict(self, target_id: str) -> None:
        """Enforce maximum series capacity per target to prevent memory bloat."""
        target_cache = self._target_states.get(target_id, {})
        if len(target_cache) >= self.max_series_per_target:
            # First attempt stale purge
            self.purge_stale_series(target_id)
            # If still over limit, evict the oldest 10%
            if len(target_cache) >= self.max_series_per_target:
                sorted_by_seen = sorted(target_cache.items(), key=lambda item: item[1].last_seen_at)
                evict_count = max(1, len(target_cache) // 10)
                for i in range(evict_count):
                    k = sorted_by_seen[i][0]
                    target_cache.pop(k, None)

