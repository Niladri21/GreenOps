"""GreenOps Telemetry Retry and Backoff Manager.

Manages retry strategies, jittered exponential backoff intervals,
HTTP status classification (transient retryable vs client contract errors),
and Retry-After header parsing for resilient telemetry delivery.
"""

from __future__ import annotations

import logging
import random
import time
from email.utils import parsedate_to_datetime
from typing import Optional, Set

logger = logging.getLogger("greenops.monitoring.services.retry")

# Transient status codes that MUST be retried
RETRYABLE_STATUS_CODES: Set[int] = {
    408,  # Request Timeout
    429,  # Too Many Requests / Rate Limited
    500,  # Internal Server Error
    502,  # Bad Gateway
    503,  # Service Unavailable
    504,  # Gateway Timeout
}

# Terminal status codes that represent client/contract faults and MUST NOT be retried
NON_RETRYABLE_STATUS_CODES: Set[int] = {
    400,  # Bad Request (malformed telemetry)
    401,  # Unauthorized (invalid or expired credentials)
    403,  # Forbidden (insufficient permissions)
    404,  # Not Found (invalid endpoint path)
    422,  # Unprocessable Entity (schema validation failure)
}


class RetryManager:
    """Calculates backoff intervals and classifies transmission errors."""

    def __init__(
        self,
        max_retries: int = 3,
        backoff_base: float = 1.0,
        backoff_max: float = 60.0,
        jitter: bool = True,
    ) -> None:
        """Initialize RetryManager with backoff parameters.

        Args:
            max_retries: Maximum transmission attempts before abandoning batch.
            backoff_base: Base exponential factor in seconds.
            backoff_max: Maximum ceiling in seconds.
            jitter: Whether to add random jitter to prevent thundering herd.
        """
        self.max_retries: int = max(0, max_retries)
        self.backoff_base: float = max(0.1, backoff_base)
        self.backoff_max: float = max(self.backoff_base, backoff_max)
        self.jitter: bool = jitter

    def is_retryable_status(self, status_code: int) -> bool:
        """Determine whether an HTTP status code warrants retry."""
        return status_code in RETRYABLE_STATUS_CODES

    def compute_backoff(
        self,
        attempt: int,
        retry_after_header: Optional[str] = None,
    ) -> float:
        """Calculate wait duration in seconds for the given attempt.

        Prioritizes server-provided Retry-After header if present and valid;
        otherwise calculates jittered exponential backoff: base * (2 ** attempt) + jitter.
        """
        # 1. Inspect server-provided Retry-After header
        if retry_after_header:
            parsed_wait = self._parse_retry_after(retry_after_header)
            if parsed_wait is not None:
                return min(self.backoff_max, max(0.5, parsed_wait))

        # 2. Jittered exponential backoff: base * 2^(attempt - 1)
        raw_backoff = self.backoff_base * (2 ** max(0, attempt - 1))
        capped = min(self.backoff_max, raw_backoff)

        if self.jitter:
            # Full jitter: random uniform between 0.5 * backoff and 1.5 * backoff
            jitter_delta = random.uniform(-0.25 * capped, 0.25 * capped)
            return max(0.2, min(self.backoff_max, capped + jitter_delta))

        return capped

    @staticmethod
    def _parse_retry_after(header_val: str) -> Optional[float]:
        """Safely parse Retry-After header as integer seconds or HTTP-date."""
        clean = header_val.strip()
        try:
            # Case 1: Simple integer seconds
            return float(clean)
        except ValueError:
            pass

        try:
            # Case 2: RFC 2822 HTTP date
            target_dt = parsedate_to_datetime(clean)
            now = time.time()
            delta = target_dt.timestamp() - now
            return max(0.0, delta)
        except Exception:
            return None

