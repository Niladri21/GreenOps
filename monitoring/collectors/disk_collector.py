"""GreenOps Monitoring Disk Metrics Collector.

Extracts filesystem capacity across all accessible mounted partitions (Windows drive
letters and Linux mount points) and cumulative read/write disk I/O counters,
conforming to the unified BaseCollector contract and DiskStats schema.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import (
        DiscoveredResource,
        DiskPartitionStats,
        DiskStats,
    )
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        DiscoveredResource,
        DiskPartitionStats,
        DiskStats,
    )

logger = logging.getLogger("greenops.monitoring.collectors.DiskCollector")


class DiskCollector(BaseCollector):
    """Collector for multi-partition filesystem storage capacity and device I/O counters."""

    # Default pseudo, memory, or virtual filesystems to ignore on Unix/Linux
    DEFAULT_EXCLUDED_FSTYPES: Sequence[str] = (
        "squashfs",
        "tmpfs",
        "devtmpfs",
        "overlay",
        "iso9660",
        "nullfs",
        "autofs",
        "proc",
        "sysfs",
    )

    def __init__(
        self,
        mount_point: Optional[str] = None,
        excluded_mounts: Optional[Sequence[str]] = None,
        excluded_fstypes: Optional[Sequence[str]] = None,
    ) -> None:
        """Initialize DiskCollector with configurable primary mount and exclusions.

        Args:
            mount_point: Optional explicit primary volume path (e.g. 'C:\\' or '/').
            excluded_mounts: Optional paths of mount points to skip.
            excluded_fstypes: Optional filesystem types to skip (e.g. 'tmpfs').
        """
        super().__init__(
            name="DiskCollector",
            source="on_prem",
            provider="local",
            schema_model=DiskStats,
        )
        self.mount_point: str = mount_point or self._resolve_primary_mount()
        self.excluded_mounts: Set[str] = set(excluded_mounts or [])
        self.excluded_fstypes: Set[str] = {
            fs.lower() for fs in (excluded_fstypes or self.DEFAULT_EXCLUDED_FSTYPES)
        }

    @staticmethod
    def _resolve_primary_mount() -> str:
        """Dynamically detect the system root drive without hardcoding 'C:\\'.

        On Windows: Checks %SystemDrive% first (commonly C:), falls back to C:\\.
        On POSIX: Uses root directory '/'.
        """
        if sys.platform.startswith("win"):
            system_drive = os.environ.get("SystemDrive", "C:")
            if not system_drive.endswith("\\"):
                system_drive = f"{system_drive}\\"
            return system_drive
        return "/"

    def _discover_partitions(self) -> List[Any]:
        """Discover mounted physical partitions safely across platforms."""
        try:
            # Query physical/real partitions (all=False filters many virtual filesystems)
            partitions = psutil.disk_partitions(all=False)
            if partitions:
                return partitions
        except (PermissionError, OSError, Exception) as exc:
            self.logger.debug("psutil.disk_partitions(all=False) failed: %s", exc)

        try:
            return psutil.disk_partitions(all=True)
        except Exception as exc:
            self.logger.warning("Failed to enumerate disk partitions: %s", exc)
            return []

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Collect storage space for all accessible partitions and cumulative I/O.

        Args:
            resource: Optional target resource specification (defaults to local host).

        Returns:
            Optional[Dict[str, Any]]: Metrics conforming to the DiskStats schema.
        """
        raw_partitions = self._discover_partitions()
        collected_partitions: List[Dict[str, Any]] = []

        primary_usage: Optional[Dict[str, Any]] = None
        first_valid_usage: Optional[Dict[str, Any]] = None

        # Normalized primary mount representation for robust matching
        norm_primary = os.path.normpath(self.mount_point).lower()

        # 1. Enumerate and collect metrics per partition
        for part in raw_partitions:
            m_point = part.mountpoint
            if not m_point:
                continue

            # Check exclusions
            if m_point in self.excluded_mounts:
                continue

            fstype_clean = (part.fstype or "").lower()
            if fstype_clean in self.excluded_fstypes:
                continue

            # Query volume capacity, safely trapping unready drives or permission denials
            try:
                usage = psutil.disk_usage(m_point)
                total_bytes = int(max(0, usage.total))
                used_bytes = int(max(0, usage.used))
                free_bytes = int(max(0, usage.free))
                usage_percent = float(max(0.0, min(100.0, usage.percent)))

                part_record: Dict[str, Any] = {
                    "device": part.device or m_point,
                    "mount_point": m_point,
                    "fstype": part.fstype or None,
                    "total_bytes": total_bytes,
                    "used_bytes": used_bytes,
                    "free_bytes": free_bytes,
                    "usage_percent": usage_percent,
                    "opts": part.opts or None,
                }
                collected_partitions.append(part_record)

                if first_valid_usage is None:
                    first_valid_usage = part_record

                # Check if this volume matches the configured primary mount point
                if os.path.normpath(m_point).lower() == norm_primary:
                    primary_usage = part_record

            except (PermissionError, OSError, Exception) as part_err:
                # Common on Windows for empty optical drives (WinError 21) or locked network shares
                self.logger.debug(
                    "Skipping inaccessible partition '%s' (%s): %s",
                    m_point,
                    part.device,
                    part_err,
                )
                continue

        # 2. Fallback for test harnesses mocking psutil.disk_usage directly without partitions
        if not collected_partitions and self.mount_point:
            try:
                usage = psutil.disk_usage(self.mount_point)
                total_bytes = int(max(0, usage.total))
                used_bytes = int(max(0, usage.used))
                free_bytes = int(max(0, usage.free))
                usage_percent = float(max(0.0, min(100.0, usage.percent)))

                fallback_record: Dict[str, Any] = {
                    "device": self.mount_point,
                    "mount_point": self.mount_point,
                    "fstype": None,
                    "total_bytes": total_bytes,
                    "used_bytes": used_bytes,
                    "free_bytes": free_bytes,
                    "usage_percent": usage_percent,
                    "opts": None,
                }
                collected_partitions.append(fallback_record)
                primary_usage = fallback_record
            except Exception as usage_err:
                self.logger.warning(
                    "Direct query on primary mount '%s' failed: %s",
                    self.mount_point,
                    usage_err,
                )

        # Determine primary volume metrics for backward-compatible top-level fields
        resolved_primary = primary_usage or first_valid_usage
        if resolved_primary is None:
            self.logger.warning("No accessible disk partitions could be measured.")
            return None

        # 3. Cumulative storage device I/O counters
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
            "total_bytes": resolved_primary["total_bytes"],
            "used_bytes": resolved_primary["used_bytes"],
            "free_bytes": resolved_primary["free_bytes"],
            "usage_percent": resolved_primary["usage_percent"],
            "read_bytes": read_bytes,
            "write_bytes": write_bytes,
            "read_count": read_count,
            "write_count": write_count,
            "mount_point": resolved_primary["mount_point"],
            "device": resolved_primary.get("device"),
            "fstype": resolved_primary.get("fstype"),
            "partitions": collected_partitions,
        }
