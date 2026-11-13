"""FastAPI Application Package for GreenOps ML Module (Phase 5)."""

from __future__ import annotations

from typing import Any

__all__ = ["create_app", "app"]


def __getattr__(name: str) -> Any:
    """Lazy-export create_app and app to prevent circular imports within ml.api.*."""
    if name in ("create_app", "app"):
        from ml.api import main

        return getattr(main, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

