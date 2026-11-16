"""GreenOps Telemetry Security, Secret Redaction and Credential Sanitizer.

Provides logging filters and sanitization utilities to prevent API keys,
Bearer tokens, authorization headers, and credentials from ever appearing
in application logs, exception messages, or error dumps.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional, Sequence
from urllib.parse import urlparse, urlunparse

# Regex patterns matching sensitive tokens, credentials, and headers
BEARER_TOKEN_REGEX = re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{6,}", re.IGNORECASE)
API_KEY_HEADER_REGEX = re.compile(r"((?:X-API-Key|api[_-]?key|token|secret)[:=]\s*)[A-Za-z0-9_\-\.]{6,}", re.IGNORECASE)
PASSWORD_REGEX = re.compile(r"((?:password|passwd|secret)[:=]\s*)[^\s,;&]+", re.IGNORECASE)


def sanitize_url(url: Optional[str]) -> str:
    """Scrub embedded basic-auth user:password credentials from URLs."""
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        if parsed.username or parsed.password:
            hostname = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            netloc = f"***:***@{hostname}{port}"
            sanitized = parsed._replace(netloc=netloc)
            return urlunparse(sanitized)
        return url
    except Exception:
        return re.sub(r"://([^:@]+):([^@]+)@", r"://***:***@", url)


def sanitize_text(text: str, known_secrets: Optional[Sequence[str]] = None) -> str:
    """Sanitize strings by redacting Bearer tokens, API keys, and known secrets."""
    if not text:
        return text

    sanitized = text
    # 1. Redact known secrets explicitly
    if known_secrets:
        for secret in known_secrets:
            if secret and len(secret) > 3:
                sanitized = sanitized.replace(secret, "**********")

    # 2. Pattern-based redaction
    sanitized = BEARER_TOKEN_REGEX.sub(r"\1**********", sanitized)
    sanitized = API_KEY_HEADER_REGEX.sub(r"\1**********", sanitized)
    sanitized = PASSWORD_REGEX.sub(r"\1**********", sanitized)
    return sanitized


def sanitize_headers(headers: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a copy of headers with authorization tokens masked."""
    if not headers:
        return {}

    sanitized: Dict[str, Any] = {}
    sensitive_keys = {
        "authorization",
        "x-api-key",
        "api-key",
        "apikey",
        "token",
        "cookie",
        "set-cookie",
        "proxy-authorization",
    }

    for k, v in headers.items():
        if k.lower() in sensitive_keys:
            str_val = str(v)
            if str_val.lower().startswith("bearer "):
                sanitized[k] = "Bearer **********"
            else:
                sanitized[k] = "**********"
        else:
            sanitized[k] = v

    return sanitized


class SecretRedactionFilter(logging.Filter):
    """Logging filter automatically sanitizing log records and exception messages."""

    def __init__(self, known_secrets: Optional[Sequence[str]] = None) -> None:
        super().__init__()
        self.known_secrets: Sequence[str] = known_secrets or []

    def filter(self, record: logging.LogRecord) -> bool:
        """Sanitize record.msg and args before formatting."""
        if isinstance(record.msg, str):
            record.msg = sanitize_text(record.msg, self.known_secrets)

        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: sanitize_text(str(v), self.known_secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_text(str(a), self.known_secrets) if isinstance(a, str) else a
                    for a in record.args
                )

        return True


def install_global_secret_redaction(known_secrets: Optional[Sequence[str]] = None) -> None:
    """Attach SecretRedactionFilter to root logger and active handlers."""
    redaction_filter = SecretRedactionFilter(known_secrets=known_secrets)
    root_logger = logging.getLogger()
    root_logger.addFilter(redaction_filter)
    for handler in root_logger.handlers:
        handler.addFilter(redaction_filter)

