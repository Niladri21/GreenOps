"""GreenOps Monitor System Collector Module."""

from __future__ import annotations

import logging
import platform
import socket
import time
from datetime import datetime, timezone
from typing import Optional

import psutil

try:
    from core.identity import get_or_create_server_id
    from core.models import SystemStats
except ImportError:
    from greenops_monitor.core.identity import get_or_create_server_id  # type: ignore
    from greenops_monitor.core.models import SystemStats  # type: ignore

logger = logging.getLogger("greenops.monitor.collectors.system")


class SystemCollector:
    """Collector for persistent host identity, operating system, and system boot telemetry."""

    def __init__(self, explicit_server_id: Optional[str] = None) -> None:
        self.server_id: str = get_or_create_server_id(explicit_server_id)
        self.hostname: str = socket.gethostname() or platform.node() or "unknown-host"
        self.operating_system: str = platform.system().lower() or "unknown"
        self.os_version: Optional[str] = platform.version() or platform.release() or None

    def collect(self) -> Optional[SystemStats]:
        """Harvest system identity, boot time, and host uptime.

        Returns:
            Optional[SystemStats]: Validated system stats or None on failure.
        """
        try:
            boot_time_utc: Optional[datetime] = None
            uptime_seconds: Optional[float] = None

            try:
                boot_ts = psutil.boot_time()
                if boot_ts > 0:
                    boot_time_utc = datetime.fromtimestamp(boot_ts, tz=timezone.utc)
                    uptime_seconds = max(0.0, time.time() - boot_ts)
            except Exception as b_err:
                logger.warning(f"Unable to determine system boot time: {b_err}")

            return SystemStats(
                server_id=self.server_id,
                hostname=self.hostname,
                operating_system=self.operating_system,
                os_version=self.os_version,
                boot_time_utc=boot_time_utc,
                uptime_seconds=uptime_seconds,
                timestamp_utc=datetime.now(timezone.utc),
            )
        except Exception as exc:
            logger.error(f"Operational failure during system stats collection: {exc}", exc_info=True)
            return None

    def collect_dict(self) -> Optional[dict]:
        """Harvest host system metadata and return as a standardized dictionary."""
        stats = self.collect()
        if not stats:
            return None
        return {
            "server_id": stats.server_id,
            "hostname": stats.hostname,
            "operating_system": stats.operating_system,
            "os_version": stats.os_version,
            "boot_time": stats.boot_time_utc.isoformat() if stats.boot_time_utc else None,
            "uptime_seconds": stats.uptime_seconds,
            "timestamp_utc": stats.timestamp_utc.isoformat() if stats.timestamp_utc else None,
        }
