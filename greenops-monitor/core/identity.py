"""GreenOps Monitor Persistent Host Identification Module."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger("greenops.monitor.core.identity")

_DEFAULT_ID_FILE: Path = Path(__file__).resolve().parent.parent / ".server_id"


def validate_uuid(value: str) -> bool:
    """Check whether a string conforms to a valid UUID format."""
    try:
        uuid.UUID(str(value).strip())
        return True
    except (ValueError, AttributeError):
        return False


def get_or_create_server_id(
    configured_id: Optional[str] = None,
    storage_path: Optional[Path] = None,
) -> str:
    """Retrieve existing persistent server identifier or generate and cache a new UUIDv4.

    Args:
        configured_id: Explicit environment override if provided.
        storage_path: Path to cache file (defaults to greenops-monitor/.server_id).

    Returns:
        str: Validated persistent server UUID.
    """
    # 1. Respect explicit valid override if provided
    if configured_id and configured_id.strip():
        clean_override = configured_id.strip()
        if validate_uuid(clean_override):
            return clean_override
        # Derive deterministic UUIDv5 if non-standard string is provided
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, clean_override))

    target_file = storage_path or _DEFAULT_ID_FILE

    # 2. Check local disk cache
    if target_file.exists():
        try:
            cached_text = target_file.read_text(encoding="utf-8").strip()
            if cached_text and validate_uuid(cached_text):
                return cached_text
        except Exception as read_err:
            logger.warning("Failed to read server identity cache: %s", read_err)

    # 3. Generate fresh UUIDv4 and persist
    new_server_id = str(uuid.uuid4())
    try:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(new_server_id, encoding="utf-8")
        logger.info("Generated new persistent server identifier: %s", new_server_id)
    except Exception as write_err:
        logger.error("Failed to persist server identifier to %s: %s", target_file, write_err)

    return new_server_id
