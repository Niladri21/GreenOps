"""GreenOps Monitor Backend Authentication Module."""

from __future__ import annotations

import logging
from typing import Dict, Optional

logger = logging.getLogger("greenops.monitor.backend.auth")

DEFAULT_USER_AGENT = "GreenOps-Monitor-Agent/1.0"


def get_auth_headers(api_key: Optional[str] = None) -> Dict[str, str]:
    """Generate standardized HTTP request headers for backend API communication.

    Args:
        api_key: Optional API key or Bearer JWT token.

    Returns:
        Dict[str, str]: Header dictionary including content negotiation and authorization.
    """
    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": DEFAULT_USER_AGENT,
    }

    if not api_key or not api_key.strip():
        return headers

    clean_key = api_key.strip()

    # Detect if bearer prefix is already included
    if clean_key.lower().startswith("bearer "):
        headers["Authorization"] = clean_key
    elif "." in clean_key and len(clean_key.split(".")) == 3:
        # Standard JWT token structure (header.payload.signature)
        headers["Authorization"] = f"Bearer {clean_key}"
    else:
        # Standard API secret key
        headers["X-API-Key"] = clean_key

    return headers
