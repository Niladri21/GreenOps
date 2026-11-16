"""GreenOps Monitoring Agent Configuration Manager.

Handles environment configuration via pydantic-settings with a `GREENOPS_` prefix,
manages persistent hardware-derived server identification, and enforces secure,
authenticated, and bounded telemetry transmission settings.
"""

from __future__ import annotations

import json
import logging
import platform
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

try:
    from monitoring.formatters.telemetry import DiscoveredResource
except ImportError:
    from formatters.telemetry import DiscoveredResource  # type: ignore[no-redef]

logger = logging.getLogger("greenops.monitoring.config")

# Base directory dynamically resolved to the monitoring package root
_MONITORING_ROOT: Path = Path(__file__).resolve().parent.parent


class PrometheusTargetConfig(BaseModel):
    """Specification and connection configuration for a Prometheus / Node Exporter scrape target."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_id: str = Field(
        ...,
        min_length=1,
        description="Unique identifier for this target (e.g. 'node-linux-srv01').",
    )
    name: Optional[str] = Field(
        default=None,
        description="Human-readable label for this target.",
    )
    host: str = Field(
        ...,
        min_length=1,
        description="Target network hostname or IP address.",
    )
    port: int = Field(
        default=9100,
        ge=1,
        le=65535,
        description="Target TCP port (default 9100 for Node Exporter, 9182 for Windows Exporter).",
    )
    path: str = Field(
        default="/metrics",
        min_length=1,
        description="HTTP request path exposing telemetry metrics.",
    )
    scheme: str = Field(
        default="http",
        description="Communication protocol scheme ('http' or 'https').",
    )
    profile: str = Field(
        default="node_exporter",
        description="Target profile ('node_exporter', 'windows_exporter', or 'generic_prometheus').",
    )
    source: str = Field(
        default="remote",
        description="Infrastructure tier classification ('remote', 'on_prem', or 'cloud').",
    )
    provider: str = Field(
        default="node_exporter",
        description="Exporter provider ('node_exporter', 'windows_exporter', or 'prometheus').",
    )
    operating_system: str = Field(
        default="linux",
        description="Target operating system ('linux', 'windows', 'unix').",
    )
    scrape_interval_seconds: int = Field(
        default=60,
        ge=1,
        description="Desired scraping frequency in seconds.",
    )
    timeout_seconds: float = Field(
        default=10.0,
        gt=0.0,
        le=300.0,
        description="HTTP request timeout in seconds.",
    )
    tls_verify: bool = Field(
        default=True,
        description="Whether to verify TLS certificates when scheme is https.",
    )
    tls_ca_bundle: Optional[str] = Field(
        default=None,
        description="Optional filesystem path to a custom trusted CA certificate bundle.",
    )
    auth_token: Optional[SecretStr] = Field(
        default=None,
        description="Optional Bearer token for HTTP Authorization header.",
    )
    basic_auth: Optional[Tuple[str, SecretStr]] = Field(
        default=None,
        description="Optional tuple of (username, password) for HTTP Basic Authentication.",
    )
    custom_labels: Dict[str, str] = Field(
        default_factory=dict,
        description="Custom dimensions or metadata tags associated with this target.",
    )
    enabled: bool = Field(
        default=True,
        description="Whether this scrape target is actively monitored.",
    )

    @field_validator("scheme")
    @classmethod
    def validate_scheme(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in ("http", "https"):
            raise ValueError(f"Unsupported scheme '{v}'. Must be 'http' or 'https'.")
        return cleaned

    @field_validator("path")
    @classmethod
    def validate_path(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned

    @field_validator("profile")
    @classmethod
    def validate_profile(cls, v: str) -> str:
        cleaned = v.strip().lower()
        valid = ("node_exporter", "windows_exporter", "generic_prometheus")
        if cleaned not in valid:
            raise ValueError(f"Unsupported profile '{v}'. Must be one of {valid}.")
        return cleaned

    @model_validator(mode="after")
    def validate_auth_and_profile_defaults(self) -> PrometheusTargetConfig:
        if self.auth_token is not None and self.basic_auth is not None:
            raise ValueError("Target cannot specify both auth_token and basic_auth simultaneously.")
        return self

    @property
    def url(self) -> str:
        """Construct the full target metrics endpoint URL."""
        return f"{self.scheme}://{self.host}:{self.port}{self.path}"

    @property
    def sanitized_url(self) -> str:
        """Return the target URL without any embedded credentials."""
        parsed = urlparse(self.url)
        netloc = parsed.hostname or self.host
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        return f"{parsed.scheme}://{netloc}{parsed.path}"

    def to_discovered_resource(self) -> DiscoveredResource:
        """Map this scrape target to a standardized GreenOps DiscoveredResource."""
        resource_name = self.name or f"{self.host}:{self.port}"
        env = "onpremises" if self.source in ("on_prem", "remote") else "cloud"
        return DiscoveredResource(
            resource_id=self.target_id,
            resource_type=f"{self.provider}_target",
            source=self.source,
            provider=self.provider,
            resource_name=resource_name,
            hostname=self.host,
            region=self.custom_labels.get("region"),
            environment=env,
            operating_system=self.operating_system,
            status="healthy" if self.enabled else "stopped",
            metadata={
                "endpoint_url": self.sanitized_url,
                "port": self.port,
                "scheme": self.scheme,
                "path": self.path,
                "profile": self.profile,
                "custom_labels": self.custom_labels,
                "enabled": self.enabled,
            },
        )



class Settings(BaseSettings):
    """Central configuration specification for GreenOps Monitoring Agent."""

    model_config = SettingsConfigDict(
        env_prefix="GREENOPS_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ==========================================
    # 1. Telemetry Polling & Buffer Controls
    # ==========================================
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
        description="Legacy alias for maximum telemetry payloads in memory buffer.",
    )
    buffer_max_samples: int = Field(
        default=10000,
        ge=10,
        description="Maximum in-memory telemetry samples before backpressure kicks in.",
    )

    # ==========================================
    # 2. Server Identification Override
    # ==========================================
    server_id: Optional[str] = Field(
        default=None,
        description="Optional explicit server identifier override.",
    )
    agent_id: Optional[str] = Field(
        default=None,
        description="Alias for server_id (AGENT_ID).",
    )
    agent_version: str = Field(
        default="1.0.0",
        description="Release version of the GreenOps monitoring agent.",
    )

    # ==========================================
    # 3. Logging Controls
    # ==========================================
    log_level: str = Field(
        default="INFO",
        description="Root logging severity level (DEBUG, INFO, WARNING, ERROR).",
    )

    # ==========================================
    # 3b. Internal Prometheus Exposition Server
    # ==========================================
    metrics_server_enabled: bool = Field(
        default=False,
        description="Whether to run the internal Prometheus /metrics HTTP exposition server.",
    )
    metrics_server_host: str = Field(
        default="0.0.0.0",
        description="Bind host IP address for internal Prometheus metrics server.",
    )
    metrics_server_port: int = Field(
        default=9101,
        ge=1,
        le=65535,
        description="TCP port for internal Prometheus metrics server (default: 9101).",
    )

    # ==========================================
    # 4. Collector Feature Toggles
    # ==========================================
    collection_enabled: bool = Field(
        default=True,
        description="Master switch enabling or pausing telemetry collection cycles.",
    )
    collect_cpu: bool = Field(
        default=True,
        description="Toggle CPU telemetry collection.",
    )
    enable_cpu: Optional[bool] = Field(
        default=None,
        description="Alias for collect_cpu (ENABLE_CPU).",
    )
    collect_memory: bool = Field(
        default=True,
        description="Toggle memory and swap telemetry collection.",
    )
    enable_memory: Optional[bool] = Field(
        default=None,
        description="Alias for collect_memory (ENABLE_MEMORY).",
    )
    collect_disk: bool = Field(
        default=True,
        description="Toggle disk filesystem capacity and I/O collection.",
    )
    enable_disk: Optional[bool] = Field(
        default=None,
        description="Alias for collect_disk (ENABLE_DISK).",
    )
    collect_network: bool = Field(
        default=True,
        description="Toggle network interface throughput and packet collection.",
    )
    enable_network: Optional[bool] = Field(
        default=None,
        description="Alias for collect_network (ENABLE_NETWORK).",
    )
    collect_hardware: bool = Field(
        default=True,
        description="Toggle static hardware metadata inventory collection.",
    )
    enable_system: Optional[bool] = Field(
        default=None,
        description="Alias for collect_hardware (ENABLE_SYSTEM).",
    )

    # ==========================================
    # 5. Collector Exclusions & Refresh Limits
    # ==========================================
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

    # ==========================================
    # 6. Exporter Selection & Delivery Modes
    # ==========================================
    primary_exporter_type: str = Field(
        default="csv",
        description="Primary telemetry export sink: 'csv' (standalone mode) or 'http' (centralized backend).",
    )
    delivery_mode: str = Field(
        default="local",
        description="Delivery mode: 'local' (CSV/spool only), 'cloud' (HTTPS backend), or 'hybrid'.",
    )
    csv_export_file_path: Path = Field(
        default=_MONITORING_ROOT / "data" / "historical_telemetry.csv",
        description="Destination path for incremental CSV telemetry exports.",
    )
    csv_output_path: Optional[Path] = Field(
        default=None,
        description="Configurable alias destination path for CSV exports (CSV_OUTPUT_PATH).",
    )

    # ==========================================
    # 7. Backend Target & Endpoint Configuration
    # ==========================================
    backend_url: Optional[str] = Field(
        default=None,
        description="Base URL of GreenOps backend (e.g. 'https://api.greenops.io').",
    )
    metrics_endpoint: str = Field(
        default="/api/v1/telemetry",
        description="Telemetry ingestion API endpoint path.",
    )
    backend_api_url: Optional[str] = Field(
        default=None,
        description="Full URL alias for backend ingestion endpoint (e.g. 'https://api.greenops.io/api/v1/telemetry').",
    )

    # ==========================================
    # 8. Authentication & Secret Management
    # ==========================================
    auth_type: str = Field(
        default="api_key",
        description="Authentication mechanism: 'api_key' or 'bearer'.",
    )
    api_key: Optional[SecretStr] = Field(
        default=None,
        description="Secure backend credential token (masked in logs and representations).",
    )
    backend_api_key: Optional[SecretStr] = Field(
        default=None,
        description="Legacy alias for api_key (masked in logs and representations).",
    )
    auth_header_name: str = Field(
        default="X-API-Key",
        description="Header name when auth_type='api_key'.",
    )

    # ==========================================
    # 9. Network Resilience, Timeouts & Retries
    # ==========================================
    request_timeout: float = Field(
        default=10.0,
        ge=1.0,
        description="HTTP request timeout in seconds.",
    )
    max_retries: int = Field(
        default=5,
        ge=0,
        description="Maximum transmission retry attempts before spooling.",
    )
    retry_backoff_base: float = Field(
        default=2.0,
        ge=1.0,
        description="Base exponential backoff factor in seconds.",
    )
    retry_backoff_max: float = Field(
        default=300.0,
        ge=5.0,
        description="Maximum exponential backoff delay ceiling in seconds.",
    )
    batch_size: int = Field(
        default=50,
        ge=1,
        description="Telemetry batch size for network transmission.",
    )

    # ==========================================
    # 10. TLS Security & Certificate Verification
    # ==========================================
    tls_verify: bool = Field(
        default=True,
        description="Enforce strict TLS certificate verification.",
    )
    tls_ca_bundle: Optional[Path] = Field(
        default=None,
        description="Optional path to trusted custom CA certificate bundle.",
    )
    allow_insecure_http: bool = Field(
        default=False,
        description="Development-only toggle permitting unencrypted HTTP strictly on loopback (127.0.0.1/localhost).",
    )

    # ==========================================
    # 11. Bounded Local Spooling Storage
    # ==========================================
    spool_directory: Path = Field(
        default=_MONITORING_ROOT / "data" / "spool",
        description="Local directory for spooling failed payloads when backend is unreachable.",
    )
    fallback_export_dir: Optional[Path] = Field(
        default=None,
        description="Legacy alias for spool_directory.",
    )
    spool_max_bytes: int = Field(
        default=536870912,  # 512 MB
        ge=1048576,
        description="Total storage ceiling for spool directory in bytes.",
    )
    spool_max_file_bytes: int = Field(
        default=10485760,  # 10 MB
        ge=65536,
        description="Maximum byte size per JSONL spool file before rotation.",
    )
    spool_retention_days: int = Field(
        default=30,
        ge=1,
        description="Retention limit in days for archived/spooled records.",
    )
    server_id_file_path: Path = Field(
        default=_MONITORING_ROOT / ".server_id",
        description="Path to hidden file caching hardware-derived server identifier.",
    )

    # ==========================================
    # 12. Prometheus & Node Exporter Targets
    # ==========================================
    prometheus_enabled: bool = Field(
        default=False,
        description="Master switch enabling or disabling Prometheus / Node Exporter scraping.",
    )
    prometheus_targets: List[PrometheusTargetConfig] = Field(
        default_factory=list,
        description="List of configured Prometheus / Node Exporter scrape targets.",
    )
    prometheus_target_host: Optional[str] = Field(
        default=None,
        description="Single target convenience host override (GREENOPS_PROMETHEUS_TARGET_HOST).",
    )
    prometheus_target_port: int = Field(
        default=9100,
        ge=1,
        le=65535,
        description="Single target port (default 9100 for Node Exporter, 9182 for Windows Exporter).",
    )
    prometheus_target_path: str = Field(
        default="/metrics",
        description="Single target metrics path.",
    )
    prometheus_target_profile: str = Field(
        default="node_exporter",
        description="Single target exporter profile ('node_exporter', 'windows_exporter', 'generic_prometheus').",
    )
    prometheus_target_token: Optional[SecretStr] = Field(
        default=None,
        description="Single target Bearer auth token.",
    )

    # ==========================================
    # Validators & Consistency Rules
    # ==========================================
    @field_validator("prometheus_targets", mode="before")
    @classmethod
    def parse_prometheus_targets(cls, v: Any) -> Any:
        """Support deserializing JSON strings from environment variables."""
        if isinstance(v, str):
            clean = v.strip()
            if not clean:
                return []
            try:
                parsed = json.loads(clean)
                return parsed
            except Exception as exc:
                raise ValueError(f"Failed to parse GREENOPS_PROMETHEUS_TARGETS JSON: {exc}")
        return v
    @field_validator("auth_type")
    @classmethod
    def validate_auth_type(cls, v: str) -> str:
        """Ensure auth_type is a recognized standard."""
        clean = v.strip().lower()
        if clean not in ("api_key", "bearer"):
            raise ValueError(f"Invalid auth_type '{v}'. Must be 'api_key' or 'bearer'.")
        return clean

    @field_validator("delivery_mode")
    @classmethod
    def validate_delivery_mode(cls, v: str) -> str:
        """Validate delivery_mode classification."""
        clean = v.strip().lower()
        if clean not in ("local", "cloud", "hybrid"):
            raise ValueError(f"Invalid delivery_mode '{v}'. Must be 'local', 'cloud', or 'hybrid'.")
        return clean

    @field_validator("tls_ca_bundle")
    @classmethod
    def validate_ca_bundle_exists(cls, v: Optional[Path]) -> Optional[Path]:
        """Verify custom CA bundle exists on disk if configured."""
        if v is not None and not v.exists():
            raise ValueError(f"Configured TLS CA bundle does not exist: {v}")
        return v

    @model_validator(mode="after")
    def validate_backend_security_and_urls(self) -> Settings:
        """Enforce HTTPS in production and validate loopback development permissions."""
        target_url = self.effective_backend_url
        if target_url and self.delivery_mode in ("cloud", "hybrid"):
            parsed = urlparse(target_url)
            scheme = (parsed.scheme or "").lower()
            hostname = (parsed.hostname or "").lower()

            if scheme == "http":
                is_loopback = hostname in ("localhost", "127.0.0.1", "::1")
                if not self.allow_insecure_http:
                    raise ValueError(
                        f"Insecure HTTP backend '{target_url}' is rejected. "
                        "An HTTPS backend must be used in production. "
                        "To use HTTP for local testing, set GREENOPS_ALLOW_INSECURE_HTTP=true strictly on loopback."
                    )
                if not is_loopback:
                    raise ValueError(
                        f"Insecure HTTP backend '{target_url}' rejected. "
                        "Unencrypted HTTP is strictly forbidden for non-loopback hosts even when allow_insecure_http is true."
                    )

            if scheme == "https" and not self.tls_verify and not self.allow_insecure_http:
                raise ValueError("Disabling TLS verification is prohibited in production.")

        return self

    @model_validator(mode="after")
    def resolve_feature_and_identity_aliases(self) -> Settings:
        """Resolve legacy and cross-convention aliases for toggles and identifiers."""
        if self.agent_id and not self.server_id:
            object.__setattr__(self, "server_id", self.agent_id)
        if self.enable_cpu is not None:
            object.__setattr__(self, "collect_cpu", self.enable_cpu)
        if self.enable_memory is not None:
            object.__setattr__(self, "collect_memory", self.enable_memory)
        if self.enable_disk is not None:
            object.__setattr__(self, "collect_disk", self.enable_disk)
        if self.enable_network is not None:
            object.__setattr__(self, "collect_network", self.enable_network)
        if self.enable_system is not None:
            object.__setattr__(self, "collect_hardware", self.enable_system)
        return self

    @model_validator(mode="after")
    def resolve_single_prometheus_target_fallback(self) -> Settings:
        """If a single host is configured without explicit targets, synthesize a target."""
        if self.prometheus_target_host and not self.prometheus_targets:
            port = self.prometheus_target_port
            profile = self.prometheus_target_profile.lower()
            if profile == "windows_exporter" and port == 9100:
                port = 9182
            elif profile == "generic_prometheus" and port == 9100:
                port = 9090

            provider = (
                "windows_exporter"
                if profile == "windows_exporter"
                else ("node_exporter" if profile == "node_exporter" else "prometheus")
            )
            os_family = "windows" if profile == "windows_exporter" else "linux"

            synthesized = PrometheusTargetConfig(
                target_id="default-prometheus-target",
                host=self.prometheus_target_host,
                port=port,
                path=self.prometheus_target_path,
                profile=profile,
                provider=provider,
                operating_system=os_family,
                scrape_interval_seconds=self.effective_polling_interval,
                auth_token=self.prometheus_target_token,
                timeout_seconds=self.request_timeout,
                tls_verify=self.tls_verify,
            )
            object.__setattr__(self, "prometheus_targets", [synthesized])
        return self

    # ==========================================
    # Properties for Dynamic Resolution
    # ==========================================
    @property
    def effective_csv_path(self) -> Path:
        """Resolve effective CSV export file destination."""
        return self.csv_output_path or self.csv_export_file_path

    @property
    def effective_polling_interval(self) -> int:
        """Resolve effective collection polling interval."""
        return self.monitoring_interval or self.polling_interval_seconds

    @property
    def effective_buffer_capacity(self) -> int:
        """Resolve effective memory buffer capacity limit."""
        return self.buffer_max_samples or self.buffer_max_size

    @property
    def effective_spool_dir(self) -> Path:
        """Resolve effective spool directory destination."""
        return self.fallback_export_dir or self.spool_directory

    @property
    def effective_backend_url(self) -> Optional[str]:
        """Resolve target ingestion URL from base + endpoint or legacy alias."""
        if self.backend_url and self.backend_url.strip():
            base = self.backend_url.strip().rstrip("/")
            endpoint = self.metrics_endpoint.strip()
            if not endpoint.startswith("/"):
                endpoint = f"/{endpoint}"
            return f"{base}{endpoint}"
        if self.backend_api_url and self.backend_api_url.strip():
            return self.backend_api_url.strip()
        return None

    def get_effective_api_key(self) -> Optional[str]:
        """Safely extract plain credential string for authenticated HTTP header generation."""
        target_secret = self.api_key or self.backend_api_key
        return target_secret.get_secret_value() if target_secret else None

    def get_prometheus_targets(self) -> List[PrometheusTargetConfig]:
        """Return all active and enabled Prometheus targets."""
        return [t for t in self.prometheus_targets if t.enabled]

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
