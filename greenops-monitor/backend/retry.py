"""GreenOps Monitor Retry and Backoff Management Module."""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, Optional, Set, TypeVar

logger = logging.getLogger("greenops.monitor.backend.retry")

# HTTP status codes eligible for automatic retransmission
RETRYABLE_STATUS_CODES: Set[int] = {
    408,  # Request Timeout
    429,  # Too Many Requests / Rate Limiting
    500,  # Internal Server Error
    502,  # Bad Gateway
    503,  # Service Unavailable
    504,  # Gateway Timeout
}

NON_RETRYABLE_STATUS_CODES: Set[int] = {
    400,  # Bad Request
    401,  # Unauthorized
    403,  # Forbidden
    404,  # Not Found
    422,  # Unprocessable Entity
}

T = TypeVar("T")


class RetryManager:
    """Calculates exponential backoff delays with jitter and evaluates HTTP status retryability."""

    def __init__(
        self,
        max_retries: int = 5,
        base_delay: float = 1.0,
        max_delay: float = 30.0,
        jitter_factor: float = 0.5,
    ) -> None:
        self.max_retries = max(0, max_retries)
        self.base_delay = max(0.1, base_delay)
        self.max_delay = max(self.base_delay, max_delay)
        self.jitter_factor = max(0.0, jitter_factor)

    @staticmethod
    def is_retryable_status(status_code: int) -> bool:
        """Evaluate if an HTTP status response represents a transient failure.

        Args:
            status_code: Integer HTTP status.

        Returns:
            bool: True if retryable, False if terminal client error or non-recoverable.
        """
        if status_code in RETRYABLE_STATUS_CODES:
            return True
        if status_code in NON_RETRYABLE_STATUS_CODES:
            return False
        # Treat all other 5xx as retryable, 4xx as non-retryable
        return status_code >= 500

    def calculate_backoff(self, attempt: int) -> float:
        """Calculate exponential backoff with random jitter.

        Args:
            attempt: Current zero-indexed retry attempt number.

        Returns:
            float: Delay in seconds to sleep before next transmission.
        """
        # Exponential curve: base * 2^attempt
        delay = min(self.max_delay, self.base_delay * (2 ** min(attempt, 6)))
        # Add uniform jitter to prevent thundering herd synchronization
        jitter = random.uniform(0, self.jitter_factor * delay)
        return round(delay + jitter, 3)

    def sleep_backoff(self, attempt: int) -> float:
        """Compute delay and perform blocking sleep.

        Returns:
            float: Number of seconds slept.
        """
        delay = self.calculate_backoff(attempt)
        time.sleep(delay)
        return delay
