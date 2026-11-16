"""GreenOps Monitor Backend Subpackage."""

from __future__ import annotations

try:
    from .authentication import get_auth_headers
    from .client import BackendClient
    from .retry import RetryManager
except ImportError:
    from backend.authentication import get_auth_headers  # type: ignore
    from backend.client import BackendClient  # type: ignore
    from backend.retry import RetryManager  # type: ignore

__all__ = [
    "BackendClient",
    "RetryManager",
    "get_auth_headers",
]
