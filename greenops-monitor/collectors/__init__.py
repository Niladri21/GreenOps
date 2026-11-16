"""GreenOps Monitor Collectors Subpackage."""

from __future__ import annotations

try:
    from .cpu import CPUCollector
    from .disk import DiskCollector
    from .memory import MemoryCollector
    from .network import NetworkCollector
    from .system import SystemCollector
except ImportError:
    from collectors.cpu import CPUCollector  # type: ignore
    from collectors.disk import DiskCollector  # type: ignore
    from collectors.memory import MemoryCollector  # type: ignore
    from collectors.network import NetworkCollector  # type: ignore
    from collectors.system import SystemCollector  # type: ignore

__all__ = [
    "CPUCollector",
    "MemoryCollector",
    "DiskCollector",
    "NetworkCollector",
    "SystemCollector",
]
