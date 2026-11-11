"""GreenOps Monitoring Agent Configuration Manager.

Handles environment configuration via pydantic-settings with a `GREENOPS_` prefix
and manages persistent hardware-derived server identification anchored to the module path.
"""

from __future__ import annotations

import platform
import uuid
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base directory dynamically resolved to the monitoring package root
_MONITORING_ROOT: Path = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Central configuration specification for GreenOps Monitoring Agent."""

    model_config = SettingsConfigDict(
        env_prefix="GREENOPS_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Telemetry Polling & Buffer Controls
    polling_interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Collection interval frequency in seconds.",
    )
    monitoring_interval: Optional[int] = Field(
        default=None,
        ge=1,
        description="Alias for polling_interval_seconds (MONITORING_INTERVAL).",
    )
    buffer_max_size: int = Field(
        default=1000,
        ge=10,
        description="Maximum telemetry payloads allowed in memory buffer before eviction.",
    )

    # Server Identification Override
    server_id: Optional[str] = Field(
        default=None,
        description="Optional explicit server identifier override.",
    )

    # Logging Controls
    log_level: str = Field(
        default="INFO",
        description="Root logging severity level (DEBUG, INFO, WARNING, ERROR).",
    )

    # Collector Feature Toggles
    collection_enabled: bool = Field(
        default=True,
        description="Master switch enabling or pausing telemetry collection cycles.",
    )
    collect_cpu: bool = Field(
        default=True,
        description="Toggle CPU telemetry collection.",
    )
    collect_memory: bool = Field(
        default=True,
        description="Toggle memory and swap telemetry collection.",
    )
    collect_disk: bool = Field(
        default=True,
        description="Toggle disk filesystem capacity and I/O collection.",
    )
    collect_network: bool = Field(
        default=True,
        description="Toggle network interface throughput and packet collection.",
    )
    collect_hardware: bool = Field(
        default=True,
        description="Toggle static hardware metadata inventory collection.",
    )

    # Collector Exclusions & Refresh Limits
    disk_excluded_mountpoints: List[str] = Field(
        default_factory=list,
        description="List of mount points or drive letters to exclude from disk monitoring.",
    )
    network_excluded_interfaces: List[str] = Field(
        default_factory=list,
        description="List of interface names to exclude from network monitoring.",
    )
    hardware_refresh_interval: int = Field(
        default=3600,
        ge=10,
        description="Cache duration in seconds for static hardware inventory metadata.",
    )

    # Exporter Selection & Persistence Configuration
    primary_exporter_type: str = Field(
        default="csv",
        description="Primary telemetry export sink: 'csv' (standalone mode) or 'http' (centralized backend).",
    )
    csv_export_file_path: Path = Field(
        default=_MONITORING_ROOT / "data" / "historical_telemetry.csv",
        description="Destination path for incremental CSV telemetry exports.",
    )
    csv_output_path: Optional[Path] = Field(
        default=None,
        description="Configurable alias destination path for CSV exports (CSV_OUTPUT_PATH).",
    )

    # Ingestion Backend Target (Inactive when primary_exporter_type is 'csv')
    backend_api_url: str = Field(
        default="http://localhost:8000/api/v1/telemetry",
        description="Target HTTP ingestion endpoint URL for telemetry ingestion.",
    )
    backend_api_key: Optional[str] = Field(
        default=None,
        description="Optional API authorization token passed as Bearer or custom header.",
    )

    # Export Fallbacks & Storage (dynamically anchored to monitoring module root)
    fallback_export_dir: Path = Field(
        default=_MONITORING_ROOT / "data" / "fallback",
        description="Local directory for spooling failed payloads when backend is unreachable.",
    )
    server_id_file_path: Path = Field(
        default=_MONITORING_ROOT / ".server_id",
        description="Path to hidden file caching hardware-derived server identifier.",
    )

    @property
    def effective_csv_path(self) -> Path:
        """Resolve effective CSV export file destination."""
        return self.csv_output_path or self.csv_export_file_path

    @property
    def effective_polling_interval(self) -> int:
        """Resolve effective collection polling interval."""
        return self.monitoring_interval or self.polling_interval_seconds

    def get_or_create_server_id(self) -> str:
        """Retrieve cached server identifier or derive a persistent hardware UUID.

        If `settings.server_id` is explicitly configured, it is prioritized.
        Otherwise, derives a deterministic UUIDv5 using system hardware signatures
        (node name, architecture, processor, OS) and persists it locally to prevent
        identifier drift across agent restarts.

        Returns:
            str: Canonical UUID string identifying this host.
        """
        if self.server_id and self.server_id.strip():
            return self.server_id.strip()

        if self.server_id_file_path.exists() and self.server_id_file_path.is_file():
            try:
                cached_id = self.server_id_file_path.read_text(encoding="utf-8").strip()
                if cached_id:
                    uuid.UUID(cached_id)
                    return cached_id
            except (ValueError, OSError):
                pass

        hostname: str = platform.node().strip() or "unknown-host"
        machine_arch: str = platform.machine().strip() or "unknown-arch"
        processor: str = platform.processor().strip() or "unknown-proc"
        system_os: str = platform.system().strip() or "unknown-os"

        hardware_fingerprint: str = f"{hostname}:{machine_arch}:{processor}:{system_os}"

        generated_id: str = str(
            uuid.uuid5(uuid.NAMESPACE_DNS, f"greenops.agent.{hardware_fingerprint}")
        )

        try:
            self.server_id_file_path.parent.mkdir(parents=True, exist_ok=True)
            self.server_id_file_path.write_text(generated_id, encoding="utf-8")
        except OSError:
            pass

        return generated_id


# Global singleton instance for convenient access across modules
settings = Settings()
