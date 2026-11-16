"""GreenOps Monitoring Hardware Inventory Collector.

Collects static host hardware attributes, processor topology, physical capacity,
storage/network inventories, and best-effort virtualization metadata. Caches
measurements using a configurable TTL (e.g. 3600s) to avoid expensive, redundant
hardware polling during regular 60-second telemetry cycles.
"""

from __future__ import annotations

import logging
import os
import platform
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

try:
    from monitoring.collectors.base import BaseCollector, safe_collector
    from monitoring.formatters.telemetry import (
        DiscoveredResource,
        HardwareStats,
    )
except ImportError:
    from collectors.base import BaseCollector, safe_collector  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        DiscoveredResource,
        HardwareStats,
    )

logger = logging.getLogger("greenops.monitoring.collectors.HardwareCollector")


class HardwareCollector(BaseCollector):
    """Collector for host hardware metadata and system inventory with time-based caching."""

    def __init__(self, refresh_interval_seconds: int = 3600) -> None:
        """Initialize HardwareCollector with a configurable cache refresh interval.

        Args:
            refresh_interval_seconds: Duration in seconds to cache hardware metadata (default: 3600s / 1hr).
        """
        super().__init__(
            name="HardwareCollector",
            source="on_prem",
            provider="local",
            schema_model=HardwareStats,
        )
        self.refresh_interval: int = max(10, refresh_interval_seconds)
        self._cached_data: Optional[Dict[str, Any]] = None
        self._last_refresh_time: float = 0.0
        self._lock: threading.Lock = threading.Lock()

    def _detect_virtualization(self) -> Optional[str]:
        """Detect underlying virtualization hypervisor or container environment on a best-effort basis.

        Returns:
            Optional[str]: Detected hypervisor/container technology (e.g. 'hyper-v', 'wsl', 'vmware', 'kvm')
            or None if bare metal or undetermined. Never invents a cloud provider.
        """
        # 1. WSL (Windows Subsystem for Linux) detection
        if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
            return "wsl"

        # 2. Linux virtualization checks
        if sys.platform.startswith("linux"):
            try:
                # Check DMI product name if readable
                dmi_product = Path("/sys/class/dmi/id/product_name")
                if dmi_product.exists():
                    text = dmi_product.read_text(encoding="utf-8", errors="ignore").lower()
                    if "vmware" in text:
                        return "vmware"
                    if "virtualbox" in text:
                        return "virtualbox"
                    if "kvm" in text or "qemu" in text:
                        return "kvm"
                    if "hyper-v" in text or "virtual machine" in text:
                        return "hyper-v"
            except Exception:
                pass

            try:
                # Check /proc/version or /proc/cpuinfo
                with open("/proc/version", "r", encoding="utf-8", errors="ignore") as f:
                    ver = f.read().lower()
                    if "microsoft" in ver:
                        return "wsl"
            except Exception:
                pass

        # 3. Windows virtualization detection (best effort without elevated WMI)
        elif sys.platform.startswith("win"):
            system_info = f"{platform.platform()} {platform.uname()}".lower()
            if "hyper-v" in system_info:
                return "hyper-v"
            if "vmware" in system_info:
                return "vmware"
            if "virtualbox" in system_info:
                return "virtualbox"

        return None

    def _collect_hardware_metadata(self) -> Dict[str, Any]:
        """Query system APIs for complete hardware and system inventory."""
        hostname: str = socket.gethostname().strip() or platform.node().strip() or "localhost"
        operating_system: str = platform.system().strip() or "unknown-os"
        os_version: str = f"{platform.release()} {platform.version()}".strip()
        machine_arch: Optional[str] = platform.machine().strip() or None

        # Processor brand string (safe fallback when platform.processor() is empty/invalid)
        raw_processor = platform.processor().strip()
        processor: Optional[str] = raw_processor if raw_processor else None

        # CPU core counts
        logical_cores: Optional[int] = psutil.cpu_count(logical=True)
        physical_cores: Optional[int] = psutil.cpu_count(logical=False)

        # Baseline clock frequency
        frequency_mhz: Optional[float] = None
        try:
            freq = psutil.cpu_freq()
            if freq and freq.current:
                frequency_mhz = float(max(0.0, freq.current))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

        # Total RAM
        total_memory_bytes: Optional[int] = None
        try:
            vmem = psutil.virtual_memory()
            total_memory_bytes = int(max(0, vmem.total))
        except (AttributeError, NotImplementedError, OSError, RuntimeError):
            pass

        # Storage partitions inventory
        disk_inventory: List[Dict[str, Any]] = []
        try:
            for part in psutil.disk_partitions(all=False):
                disk_inventory.append(
                    {
                        "device": part.device or part.mountpoint,
                        "mount_point": part.mountpoint,
                        "fstype": part.fstype or None,
                        "opts": part.opts or None,
                    }
                )
        except Exception as exc:
            self.logger.debug("HardwareCollector disk inventory query failed: %s", exc)

        # Network interface inventory (excluding loopback)
        network_inventory: List[Dict[str, Any]] = []
        try:
            for nic_name, addrs in psutil.net_if_addrs().items():
                clean_name = nic_name.strip().lower()
                if clean_name == "lo" or clean_name.startswith("lo") or "loopback" in clean_name:
                    continue

                addr_list: List[Dict[str, str]] = []
                for addr in addrs:
                    # Capture family name safely without exposing sensitive secrets
                    family_str = str(addr.family).split(".")[-1]
                    addr_list.append(
                        {
                            "family": family_str,
                            "address": addr.address,
                            "netmask": addr.netmask or "",
                        }
                    )

                network_inventory.append(
                    {
                        "interface_name": nic_name,
                        "addresses": addr_list,
                    }
                )
        except Exception as exc:
            self.logger.debug("HardwareCollector network inventory query failed: %s", exc)

        # Boot time
        boot_time_utc: Optional[datetime] = None
        try:
            raw_boot = psutil.boot_time()
            if raw_boot > 0:
                boot_time_utc = datetime.fromtimestamp(raw_boot, tz=timezone.utc)
        except Exception:
            pass

        virtualization = self._detect_virtualization()

        return {
            "hostname": hostname,
            "operating_system": operating_system,
            "os_version": os_version,
            "machine_arch": machine_arch,
            "processor": processor,
            "physical_cores": physical_cores,
            "logical_cores": logical_cores,
            "frequency_mhz": frequency_mhz,
            "total_memory_bytes": total_memory_bytes,
            "disk_inventory": disk_inventory,
            "network_inventory": network_inventory,
            "virtualization": virtualization,
            "boot_time_utc": boot_time_utc,
        }

    @safe_collector()
    def collect(
        self,
        resource: Optional[DiscoveredResource] = None,
    ) -> Optional[Dict[str, Any]]:
        """Return cached static hardware metadata, refreshing only when TTL expires.

        Args:
            resource: Optional target resource specification (defaults to local host).

        Returns:
            Optional[Dict[str, Any]]: Metrics conforming to the HardwareStats schema.
        """
        now = time.monotonic()

        with self._lock:
            # Check if cache is empty or expired
            if (
                self._cached_data is None
                or (now - self._last_refresh_time) >= self.refresh_interval
            ):
                self.logger.info(
                    "Refreshing static hardware inventory metadata (TTL=%ds)...",
                    self.refresh_interval,
                )
                self._cached_data = self._collect_hardware_metadata()
                self._last_refresh_time = now

            return dict(self._cached_data) if self._cached_data else None

    def invalidate_cache(self) -> None:
        """Force subsequent collection cycle to re-query hardware metadata."""
        with self._lock:
            self._cached_data = None
            self._last_refresh_time = 0.0

