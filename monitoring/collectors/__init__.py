"""GreenOps Monitoring Collectors Subpackage.

Exports unified base contracts, hardware collectors, cloud collectors,
and the centralized collector registry.
"""

from __future__ import annotations

from monitoring.collectors.aws_collector import AWSEC2Stats, AWSCollector
from monitoring.collectors.base import BaseCollector, safe_collector
from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.hardware_collector import HardwareCollector
from monitoring.collectors.memory_collector import MemoryCollector
from monitoring.collectors.network_collector import NetworkCollector
from monitoring.collectors.prometheus_collector import PrometheusCollector, PrometheusTarget
from monitoring.collectors.registry import CollectorRegistry, default_registry

__all__ = [
    "BaseCollector",
    "safe_collector",
    "CPUCollector",
    "MemoryCollector",
    "DiskCollector",
    "NetworkCollector",
    "HardwareCollector",
    "AWSCollector",
    "AWSEC2Stats",
    "PrometheusCollector",
    "PrometheusTarget",
    "CollectorRegistry",
    "default_registry",
]
