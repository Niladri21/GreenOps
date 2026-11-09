"""GreenOps Monitoring Disk Metrics Collector.

Extracts filesystem capacity and cumulative read/write disk I/O counters for the primary
system mount point (dynamically resolving `C:\\` on Windows or `/` on POSIX).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
except ImportError:
    from collectors.base import BaseCollector, safe_collector


class DiskCollector(BaseCollector):
    """Collector for primary filesystem storage capacity and device I/O counters."""

    def __init__(self, mount_point: Optional[str] = None) -> None:
        super().__init__(name="DiskCollector")
        self.mount_point: str = mount_point or self._resolve_primary_mount()

    @staticmethod
    def _resolve_primary_mount() -> str:
        if sys.platform.startswith("win"):
            system_drive = os.environ.get("SystemDrive", "C:")
            return str(Path(f"{system_drive}\\"))
        return "/"

    @safe_collector()
    def collect(self) -> Optional[Dict[str, Any]]:
        usage = psutil.disk_usage(self.mount_point)
        total_bytes = int(max(0, usage.total))
        used_bytes = int(max(0, usage.used))
        free_bytes = int(max(0, usage.free))
        usage_percent = float(max(0.0, min(100.0, usage.percent)))

        read_bytes = 0
        write_bytes = 0
        read_count = 0
        write_count = 0

        try:
            io_counters = psutil.disk_io_counters()
            if io_counters:
                read_bytes = int(max(0, io_counters.read_bytes))
                write_bytes = int(max(0, io_counters.write_bytes))
                read_count = int(max(0, io_counters.read_count))
                write_count = int(max(0, io_counters.write_count))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

        return {
            "total_bytes": total_bytes,
            "used_bytes": used_bytes,
            "free_bytes": free_bytes,
            "usage_percent": usage_percent,
            "read_bytes": read_bytes,
            "write_bytes": write_bytes,
            "read_count": read_count,
            "write_count": write_count,
            "mount_point": self.mount_point,
        }

