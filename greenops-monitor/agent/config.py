"""GreenOps Monitor Configuration Module."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Automatically find and load .env from greenops-monitor or project root
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if _ENV_PATH.exists():
    load_dotenv(dotenv_path=_ENV_PATH)
else:
    load_dotenv()


class MonitoringConfig(BaseSettings):
    """Central configuration for GreenOps Infrastructure Monitoring Agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 1. Collection Interval Frequency
    monitoring_interval: int = Field(
        default=60,
        ge=1,
        description="Measurement collection interval in seconds.",
    )

    # 2. Central Backend REST API Integration
    backend_url: Optional[str] = Field(
        default=None,
        description="Base URL of central backend API (e.g. http://localhost:8000).",
    )
    api_key: Optional[str] = Field(
        default=None,
        description="Authentication API key or JWT token for backend communication.",
    )
    batch_size: int = Field(
        default=50,
        ge=1,
        description="Maximum telemetry samples dispatched per HTTP transmission batch.",
    )
    request_timeout: float = Field(
        default=10.0,
        gt=0.0,
        description="HTTP request timeout in seconds.",
    )
    max_retries: int = Field(
        default=5,
        ge=0,
        description="Maximum delivery retry attempts before queuing to local outbox.",
    )

    # 3. Host Identity Override
    server_id: Optional[str] = Field(
        default=None,
        description="Explicit host server UUID override. Auto-generated and persisted if None.",
    )

    # 4. Storage & Logging Controls
    log_level: str = Field(
        default="INFO",
        description="Logging verbosity (DEBUG, INFO, WARNING, ERROR).",
    )
    database_path: str = Field(
        default="data/greenops_queue.db",
        description="Filesystem path to local SQLite durable queue database.",
    )
    csv_export_path: str = Field(
        default="data/exports/historical_telemetry.csv",
        description="Destination path for incremental historical CSV exports.",
    )

    @property
    def is_backend_configured(self) -> bool:
        """Return True if backend URL is provided."""
        return bool(self.backend_url and self.backend_url.strip())


# Global singleton instance
config = MonitoringConfig()
