"""GreenOps Prometheus & Node Exporter Metric Mapping Engine.

Translates Prometheus metric families from Node Exporter (and Windows Exporter)
into GreenOps canonical telemetry models and NormalizedTelemetry metrics.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from monitoring.collectors.prometheus.parser import MetricType, ParsedMetric, ParsedSample
    from monitoring.collectors.prometheus.state import CounterStateManager
    from monitoring.config.settings import PrometheusTargetConfig
    from monitoring.formatters.telemetry import (
        CPUStats,
        DiskPartitionStats,
        DiskStats,
        HardwareStats,
        MemoryStats,
        NetworkInterfaceStats,
        NetworkStats,
    )
except ImportError:
    from collectors.prometheus.parser import MetricType, ParsedMetric, ParsedSample  # type: ignore[no-redef]
    from collectors.prometheus.state import CounterStateManager  # type: ignore[no-redef]
    from config.settings import PrometheusTargetConfig  # type: ignore[no-redef]
    from formatters.telemetry import (  # type: ignore[no-redef]
        CPUStats,
        DiskPartitionStats,
        DiskStats,
        HardwareStats,
        MemoryStats,
        NetworkInterfaceStats,
        NetworkStats,
    )

logger = logging.getLogger("greenops.monitoring.collectors.prometheus.mapper")

# Non-physical / virtual filesystem types to exclude from disk metrics
IGNORED_FSTYPES: Set[str] = {
    "tmpfs",
    "devtmpfs",
    "overlay",
    "squashfs",
    "iso9660",
    "proc",
    "sysfs",
    "autofs",
    "cgroup",
    "cgroup2",
    "fuse.lxcfs",
    "rpc_pipefs",
    "debugfs",
    "tracefs",
    "securityfs",
    "pstore",
    "bpf",
}

# Mount point prefixes to exclude from storage accounting
IGNORED_MOUNT_PREFIXES: Tuple[str, ...] = (
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/var/lib/docker",
    "/var/lib/kubelet",
    "/snap",
)


@dataclass
class MetricMappingResult:
    """Aggregated telemetry models and canonical dictionary produced by mapping."""

    cpu: Optional[CPUStats]
    memory: Optional[MemoryStats]
    disk: Optional[DiskStats]
    network: Optional[NetworkStats]
    hardware: Optional[HardwareStats]
    canonical_metrics: Dict[str, Any]
    system_uptime_seconds: Optional[float]
    system_boot_time: Optional[datetime]


class NodeExporterMapper:
    """Extracts and computes GreenOps canonical telemetry from parsed Prometheus metrics."""

    def __init__(self, state_manager: Optional[CounterStateManager] = None) -> None:
        """Initialize mapper with state manager for rate and derivative computations."""
        self.state_mgr: CounterStateManager = state_manager or CounterStateManager()

    def map_metrics(
        self,
        target: PrometheusTargetConfig,
        metrics: Dict[str, ParsedMetric],
        observed_at: datetime,
    ) -> MetricMappingResult:
        """Map scraped metric families to GreenOps hardware stats and canonical metric dict.

        Args:
            target: Scrape target configuration.
            metrics: Map of metric name -> ParsedMetric from parser.
            observed_at: Timestamp when scrape completed.

        Returns:
            MetricMappingResult: Fully populated hardware models and canonical metrics.
        """
        obs_epoch = observed_at.timestamp()
        target_id = target.target_id
        profile = getattr(target, "profile", "node_exporter")

        if profile == "windows_exporter":
            return self._map_windows_exporter(target, metrics, obs_epoch, observed_at)

        # 1. CPU Metrics
        cpu_stats, cpu_canonical = self._map_cpu(target_id, metrics, obs_epoch)

        # 2. Memory Metrics
        mem_stats, mem_canonical = self._map_memory(metrics)

        # 3. Disk Metrics
        disk_stats, disk_canonical = self._map_disk(target_id, metrics, obs_epoch)

        # 4. Network Metrics
        net_stats, net_canonical = self._map_network(target_id, metrics, obs_epoch)

        # 5. Host & Hardware Info
        hw_stats, host_canonical, uptime_sec, boot_time = self._map_host(target, metrics, observed_at)

        # Assemble unified canonical metrics dictionary
        all_canonical: Dict[str, Any] = {}
        all_canonical.update(cpu_canonical)
        all_canonical.update(mem_canonical)
        all_canonical.update(disk_canonical)
        all_canonical.update(net_canonical)
        all_canonical.update(host_canonical)

        return MetricMappingResult(
            cpu=cpu_stats,
            memory=mem_stats,
            disk=disk_stats,
            network=net_stats,
            hardware=hw_stats,
            canonical_metrics=all_canonical,
            system_uptime_seconds=uptime_sec,
            system_boot_time=boot_time,
        )

    # ==========================================
    # 1. CPU Mapping Logic
    # ==========================================

    def _map_cpu(
        self,
        target_id: str,
        metrics: Dict[str, ParsedMetric],
        obs_epoch: float,
    ) -> Tuple[Optional[CPUStats], Dict[str, Any]]:
        """Compute per-core and aggregate CPU utilization percentage from node_cpu_seconds_total."""
        cpu_metric = metrics.get("node_cpu_seconds_total")
        if not cpu_metric or not cpu_metric.samples:
            return None, {}

        # Group samples by core: {core_id: {mode: sample}}
        cores_data: Dict[str, Dict[str, ParsedSample]] = {}
        for s in cpu_metric.samples:
            core_id = s.labels.get("cpu", "0")
            mode = s.labels.get("mode", "idle")
            cores_data.setdefault(core_id, {})[mode] = s

        per_core_percent: List[float] = []
        core_rates_available = False

        for core_id in sorted(cores_data.keys(), key=lambda x: int(x) if x.isdigit() else x):
            mode_samples = cores_data[core_id]
            core_rates: Dict[str, float] = {}

            for mode, sample in mode_samples.items():
                r = self.state_mgr.calculate_rate(
                    target_id=target_id,
                    metric_name="node_cpu_seconds_total",
                    labels={"cpu": core_id, "mode": mode},
                    current_value=sample.value,
                    current_timestamp=obs_epoch,
                )
                if r is not None:
                    core_rates[mode] = r

            if core_rates:
                core_rates_available = True
                total_rate = sum(core_rates.values())
                idle_rate = core_rates.get("idle", 0.0)

                if total_rate > 0.0:
                    busy_rate = max(0.0, total_rate - idle_rate)
                    core_pct = min(100.0, (busy_rate / total_rate) * 100.0)
                    per_core_percent.append(round(core_pct, 2))
                else:
                    per_core_percent.append(0.0)

        cpu_util_pct: Optional[float] = None
        if core_rates_available and per_core_percent:
            cpu_util_pct = round(sum(per_core_percent) / len(per_core_percent), 2)

        logical_cores = len(cores_data) if cores_data else None

        cpu_stats = (
            CPUStats(
                usage_percent=cpu_util_pct,
                logical_cores=logical_cores,
                per_cpu_percent=per_core_percent,
            )
            if cpu_util_pct is not None
            else None
        )

        canonical: Dict[str, Any] = {
            "cpu_utilization_percent": cpu_util_pct,
            "cpu_logical_cores": logical_cores,
        }

        return cpu_stats, canonical

    # ==========================================
    # 2. Memory Mapping Logic
    # ==========================================

    def _map_memory(
        self,
        metrics: Dict[str, ParsedMetric],
    ) -> Tuple[Optional[MemoryStats], Dict[str, Any]]:
        """Map Linux memory metrics (MemTotal, MemAvailable, Swap)."""
        mem_total_metric = metrics.get("node_memory_MemTotal_bytes")
        if not mem_total_metric or not mem_total_metric.samples:
            return None, {}

        total_bytes = int(mem_total_metric.samples[0].value)

        # Available memory (modern Linux preference)
        avail_metric = metrics.get("node_memory_MemAvailable_bytes")
        if avail_metric and avail_metric.samples:
            available_bytes = int(avail_metric.samples[0].value)
        else:
            # Fallback: Free + Buffers + Cached
            free_b = int(metrics["node_memory_MemFree_bytes"].samples[0].value) if "node_memory_MemFree_bytes" in metrics else 0
            buf_b = int(metrics["node_memory_Buffers_bytes"].samples[0].value) if "node_memory_Buffers_bytes" in metrics else 0
            cached_b = int(metrics["node_memory_Cached_bytes"].samples[0].value) if "node_memory_Cached_bytes" in metrics else 0
            available_bytes = free_b + buf_b + cached_b

        used_bytes = max(0, total_bytes - available_bytes)
        usage_pct = round((used_bytes / total_bytes) * 100.0, 2) if total_bytes > 0 else 0.0

        # Swap metrics
        swap_total_m = metrics.get("node_memory_SwapTotal_bytes")
        swap_free_m = metrics.get("node_memory_SwapFree_bytes")
        swap_total_b = int(swap_total_m.samples[0].value) if swap_total_m and swap_total_m.samples else None
        swap_free_b = int(swap_free_m.samples[0].value) if swap_free_m and swap_free_m.samples else None

        swap_used_b: Optional[int] = None
        swap_pct: Optional[float] = None
        if swap_total_b is not None and swap_free_b is not None:
            swap_used_b = max(0, swap_total_b - swap_free_b)
            swap_pct = round((swap_used_b / swap_total_b) * 100.0, 2) if swap_total_b > 0 else 0.0

        mem_stats = MemoryStats(
            total_bytes=total_bytes,
            available_bytes=available_bytes,
            used_bytes=used_bytes,
            usage_percent=usage_pct,
            swap_total_bytes=swap_total_b,
            swap_used_bytes=swap_used_b,
            swap_percent=swap_pct,
        )

        canonical: Dict[str, Any] = {
            "ram_total_bytes": total_bytes,
            "ram_available_bytes": available_bytes,
            "ram_used_bytes": used_bytes,
            "ram_utilization_percent": usage_pct,
            "ram_swap_total_bytes": swap_total_b,
            "ram_swap_used_bytes": swap_used_b,
            "ram_swap_percent": swap_pct,
        }

        return mem_stats, canonical

    # ==========================================
    # 3. Disk Mapping Logic
    # ==========================================

    def _map_disk(
        self,
        target_id: str,
        metrics: Dict[str, ParsedMetric],
        obs_epoch: float,
    ) -> Tuple[Optional[DiskStats], Dict[str, Any]]:
        """Map filesystem storage and disk I/O metrics filtering pseudo filesystems."""
        size_metric = metrics.get("node_filesystem_size_bytes")
        free_metric = metrics.get("node_filesystem_free_bytes")

        partitions: List[DiskPartitionStats] = []
        total_storage_bytes = 0
        total_free_bytes = 0
        primary_mount: Optional[str] = None

        if size_metric and free_metric:
            # Map mountpoint -> free sample
            free_by_mount: Dict[str, ParsedSample] = {
                s.labels.get("mountpoint", ""): s for s in free_metric.samples
            }

            for size_sample in size_metric.samples:
                mount = size_sample.labels.get("mountpoint", "")
                fstype = size_sample.labels.get("fstype", "").lower()
                device = size_sample.labels.get("device", "")

                # Filter pseudo filesystems
                if fstype in IGNORED_FSTYPES:
                    continue
                if any(mount.startswith(prefix) for prefix in IGNORED_MOUNT_PREFIXES):
                    continue
                if size_sample.value <= 0:
                    continue

                free_sample = free_by_mount.get(mount)
                if not free_sample:
                    continue

                part_size = int(size_sample.value)
                part_free = int(free_sample.value)
                part_used = max(0, part_size - part_free)
                part_pct = round((part_used / part_size) * 100.0, 2) if part_size > 0 else 0.0

                partitions.append(
                    DiskPartitionStats(
                        device=device,
                        mount_point=mount,
                        fstype=fstype,
                        total_bytes=part_size,
                        used_bytes=part_used,
                        free_bytes=part_free,
                        usage_percent=part_pct,
                    )
                )

                total_storage_bytes += part_size
                total_free_bytes += part_free
                if mount == "/" or primary_mount is None:
                    primary_mount = mount

        # Compute Disk I/O Rates across devices
        read_bytes_m = metrics.get("node_disk_read_bytes_total")
        write_bytes_m = metrics.get("node_disk_written_bytes_total")
        reads_comp_m = metrics.get("node_disk_reads_completed_total")
        writes_comp_m = metrics.get("node_disk_writes_completed_total")

        total_read_rate: Optional[float] = None
        total_write_rate: Optional[float] = None
        total_read_iops: Optional[float] = None
        total_write_iops: Optional[float] = None

        if read_bytes_m:
            rates: List[float] = []
            for s in read_bytes_m.samples:
                dev = s.labels.get("device", "")
                r = self.state_mgr.calculate_rate(target_id, "disk_read_bytes", {"device": dev}, s.value, obs_epoch)
                if r is not None:
                    rates.append(r)
            if rates:
                total_read_rate = round(sum(rates), 2)

        if write_bytes_m:
            rates = []
            for s in write_bytes_m.samples:
                dev = s.labels.get("device", "")
                r = self.state_mgr.calculate_rate(target_id, "disk_write_bytes", {"device": dev}, s.value, obs_epoch)
                if r is not None:
                    rates.append(r)
            if rates:
                total_write_rate = round(sum(rates), 2)

        if reads_comp_m:
            rates = []
            for s in reads_comp_m.samples:
                dev = s.labels.get("device", "")
                r = self.state_mgr.calculate_rate(target_id, "disk_read_ops", {"device": dev}, s.value, obs_epoch)
                if r is not None:
                    rates.append(r)
            if rates:
                total_read_iops = round(sum(rates), 2)

        if writes_comp_m:
            rates = []
            for s in writes_comp_m.samples:
                dev = s.labels.get("device", "")
                r = self.state_mgr.calculate_rate(target_id, "disk_write_ops", {"device": dev}, s.value, obs_epoch)
                if r is not None:
                    rates.append(r)
            if rates:
                total_write_iops = round(sum(rates), 2)

        if not partitions and total_read_rate is None:
            return None, {}

        total_used_bytes = max(0, total_storage_bytes - total_free_bytes)
        usage_percent = (
            round((total_used_bytes / total_storage_bytes) * 100.0, 2)
            if total_storage_bytes > 0
            else 0.0
        )

        # Extract cumulative counters across devices
        total_read_bytes = int(sum(s.value for s in read_bytes_m.samples)) if read_bytes_m else 0
        total_write_bytes = int(sum(s.value for s in write_bytes_m.samples)) if write_bytes_m else 0
        total_read_count = int(sum(s.value for s in reads_comp_m.samples)) if reads_comp_m else 0
        total_write_count = int(sum(s.value for s in writes_comp_m.samples)) if writes_comp_m else 0

        if partitions and total_storage_bytes > 0:
            disk_stats = DiskStats(
                total_bytes=total_storage_bytes,
                used_bytes=total_used_bytes,
                free_bytes=total_free_bytes,
                usage_percent=usage_percent,
                read_bytes=total_read_bytes,
                write_bytes=total_write_bytes,
                read_count=total_read_count,
                write_count=total_write_count,
                mount_point=primary_mount or "/",
                partitions=partitions,
            )
        else:
            disk_stats = None

        canonical: Dict[str, Any] = {
            "disk_total_bytes": total_storage_bytes if total_storage_bytes > 0 else None,
            "disk_used_bytes": total_used_bytes if total_storage_bytes > 0 else None,
            "disk_free_bytes": total_free_bytes if total_storage_bytes > 0 else None,
            "disk_utilization_percent": usage_percent if total_storage_bytes > 0 else None,
            "disk_read_bytes_per_sec": total_read_rate,
            "disk_write_bytes_per_sec": total_write_rate,
            "disk_read_ops_per_sec": total_read_iops,
            "disk_write_ops_per_sec": total_write_iops,
        }

        return disk_stats, canonical

    # ==========================================
    # 4. Network Mapping Logic
    # ==========================================

    def _map_network(
        self,
        target_id: str,
        metrics: Dict[str, ParsedMetric],
        obs_epoch: float,
    ) -> Tuple[Optional[NetworkStats], Dict[str, Any]]:
        """Map network interface metrics, filtering loopback and computing B/s throughput."""
        rx_bytes_m = metrics.get("node_network_receive_bytes_total")
        tx_bytes_m = metrics.get("node_network_transmit_bytes_total")

        if not rx_bytes_m and not tx_bytes_m:
            return None, {}

        interfaces: List[NetworkInterfaceStats] = []
        total_rx_bytes = 0
        total_tx_bytes = 0
        total_rx_bps: Optional[float] = None
        total_tx_bps: Optional[float] = None
        total_rx_rates: List[float] = []
        total_tx_rates: List[float] = []

        # Map interface samples by device name
        devices = {
            s.labels.get("device", "")
            for m in (rx_bytes_m, tx_bytes_m)
            if m
            for s in m.samples
            if s.labels.get("device", "") and s.labels.get("device", "") != "lo"
        }

        for dev in sorted(devices):
            rx_s = rx_bytes_m.get_sample(device=dev) if rx_bytes_m else None
            tx_s = tx_bytes_m.get_sample(device=dev) if tx_bytes_m else None

            rx_b = int(rx_s.value) if rx_s else 0
            tx_b = int(tx_s.value) if tx_s else 0
            total_rx_bytes += rx_b
            total_tx_bytes += tx_b

            # Rate computations
            rx_rate: Optional[float] = None
            if rx_s:
                rx_rate = self.state_mgr.calculate_rate(
                    target_id, "net_rx_bytes", {"device": dev}, rx_s.value, obs_epoch
                )
                if rx_rate is not None:
                    total_rx_rates.append(rx_rate)

            tx_rate: Optional[float] = None
            if tx_s:
                tx_rate = self.state_mgr.calculate_rate(
                    target_id, "net_tx_bytes", {"device": dev}, tx_s.value, obs_epoch
                )
                if tx_rate is not None:
                    total_tx_rates.append(tx_rate)

            interfaces.append(
                NetworkInterfaceStats(
                    interface_name=dev,
                    bytes_sent=tx_b,
                    bytes_recv=rx_b,
                    tx_throughput_bps=round(tx_rate, 2) if tx_rate is not None else None,
                    rx_throughput_bps=round(rx_rate, 2) if rx_rate is not None else None,
                )
            )

        if total_rx_rates:
            total_rx_bps = round(sum(total_rx_rates), 2)
        if total_tx_rates:
            total_tx_bps = round(sum(total_tx_rates), 2)

        # Packets and errors
        rx_pkts_m = metrics.get("node_network_receive_packets_total")
        tx_pkts_m = metrics.get("node_network_transmit_packets_total")
        rx_errs_m = metrics.get("node_network_receive_errs_total")
        tx_errs_m = metrics.get("node_network_transmit_errs_total")
        rx_drop_m = metrics.get("node_network_receive_drop_total")
        tx_drop_m = metrics.get("node_network_transmit_drop_total")

        rx_pkts = int(sum(s.value for s in rx_pkts_m.samples if s.labels.get("device") != "lo")) if rx_pkts_m else 0
        tx_pkts = int(sum(s.value for s in tx_pkts_m.samples if s.labels.get("device") != "lo")) if tx_pkts_m else 0
        rx_err = int(sum(s.value for s in rx_errs_m.samples if s.labels.get("device") != "lo")) if rx_errs_m else 0
        tx_err = int(sum(s.value for s in tx_errs_m.samples if s.labels.get("device") != "lo")) if tx_errs_m else 0
        rx_drop = int(sum(s.value for s in rx_drop_m.samples if s.labels.get("device") != "lo")) if rx_drop_m else 0
        tx_drop = int(sum(s.value for s in tx_drop_m.samples if s.labels.get("device") != "lo")) if tx_drop_m else 0

        net_stats = NetworkStats(
            bytes_sent=total_tx_bytes,
            bytes_recv=total_rx_bytes,
            tx_throughput_bps=total_tx_bps,
            rx_throughput_bps=total_rx_bps,
            packets_sent=tx_pkts,
            packets_recv=rx_pkts,
            err_in=rx_err,
            err_out=tx_err,
            drop_in=rx_drop,
            drop_out=tx_drop,
            interfaces=interfaces,
        )

        throughput_total = (
            round((total_rx_bps or 0.0) + (total_tx_bps or 0.0), 2)
            if (total_rx_bps is not None or total_tx_bps is not None)
            else None
        )

        canonical: Dict[str, Any] = {
            "network_bytes_sent_total": total_tx_bytes,
            "network_bytes_received_total": total_rx_bytes,
            "network_upload_bytes_per_sec": total_tx_bps,
            "network_download_bytes_per_sec": total_rx_bps,
            "network_throughput_bytes_per_sec": throughput_total,
            "network_packets_sent_total": tx_pkts,
            "network_packets_received_total": rx_pkts,
            "network_err_in_total": rx_err,
            "network_err_out_total": tx_err,
            "network_drop_in_total": rx_drop,
            "network_drop_out_total": tx_drop,
        }

        return net_stats, canonical

    # ==========================================
    # 5. Host & Hardware Mapping Logic
    # ==========================================

    def _map_host(
        self,
        target: PrometheusTargetConfig,
        metrics: Dict[str, ParsedMetric],
        observed_at: datetime,
    ) -> Tuple[Optional[HardwareStats], Dict[str, Any], Optional[float], Optional[datetime]]:
        """Map system identification, boot time, and host architecture."""
        uname_metric = metrics.get("node_uname_info")
        boot_metric = metrics.get("node_boot_time_seconds")

        hostname = target.host
        os_name = target.operating_system or "linux"
        os_version: Optional[str] = None
        machine_arch: Optional[str] = None

        if uname_metric and uname_metric.samples:
            sample = uname_metric.samples[0]
            hostname = sample.labels.get("nodename", hostname)
            os_name = sample.labels.get("sysname", os_name)
            os_version = sample.labels.get("release")
            machine_arch = sample.labels.get("machine")

        boot_time_utc: Optional[datetime] = None
        uptime_sec: Optional[float] = None

        if boot_metric and boot_metric.samples:
            boot_epoch = boot_metric.samples[0].value
            boot_time_utc = datetime.fromtimestamp(boot_epoch, tz=timezone.utc)
            uptime_sec = max(0.0, round(observed_at.timestamp() - boot_epoch, 2))

        # Check total memory for hardware inventory
        mem_total_metric = metrics.get("node_memory_MemTotal_bytes")
        total_ram = int(mem_total_metric.samples[0].value) if mem_total_metric and mem_total_metric.samples else None

        hw_stats = HardwareStats(
            hostname=hostname,
            operating_system=os_name,
            os_version=os_version,
            machine_arch=machine_arch,
            total_memory_bytes=total_ram,
            boot_time_utc=boot_time_utc,
        )

        canonical: Dict[str, Any] = {
            "system_uptime_seconds": uptime_sec,
            "system_boot_time": boot_time_utc.isoformat() if boot_time_utc else None,
            "system_hostname": hostname,
            "system_operating_system": os_name,
        }

        return hw_stats, canonical, uptime_sec, boot_time_utc

    # ==========================================
    # 6. Windows Exporter Compatibility Profile
    # ==========================================

    def _map_windows_exporter(
        self,
        target: PrometheusTargetConfig,
        metrics: Dict[str, ParsedMetric],
        obs_epoch: float,
        observed_at: datetime,
    ) -> MetricMappingResult:
        """Map Windows Exporter metric families (windows_*)."""
        target_id = target.target_id

        # CPU from windows_cpu_time_total
        cpu_m = metrics.get("windows_cpu_time_total")
        cpu_util_pct: Optional[float] = None
        per_core: List[float] = []

        if cpu_m and cpu_m.samples:
            cores: Dict[str, Dict[str, ParsedSample]] = {}
            for s in cpu_m.samples:
                core = s.labels.get("core", "0")
                mode = s.labels.get("mode", "idle")
                cores.setdefault(core, {})[mode] = s

            for core, modes in cores.items():
                total_r = 0.0
                idle_r = 0.0
                has_rates = False
                for mode, s in modes.items():
                    r = self.state_mgr.calculate_rate(target_id, "windows_cpu_time_total", {"core": core, "mode": mode}, s.value, obs_epoch)
                    if r is not None:
                        has_rates = True
                        total_r += r
                        if mode == "idle":
                            idle_r = r
                if has_rates and total_r > 0.0:
                    pct = min(100.0, max(0.0, ((total_r - idle_r) / total_r) * 100.0))
                    per_core.append(round(pct, 2))

            if per_core:
                cpu_util_pct = round(sum(per_core) / len(per_core), 2)

        cpu_stats = (
            CPUStats(usage_percent=cpu_util_pct, per_cpu_percent=per_core)
            if cpu_util_pct is not None
            else None
        )

        # Memory from windows_cs_physical_memory_bytes & windows_os_physical_memory_free_bytes
        total_ram_m = metrics.get("windows_cs_physical_memory_bytes")
        free_ram_m = metrics.get("windows_os_physical_memory_free_bytes")
        mem_stats = None
        if total_ram_m and free_ram_m and total_ram_m.samples and free_ram_m.samples:
            tot = int(total_ram_m.samples[0].value)
            free_b = int(free_ram_m.samples[0].value)
            used_b = max(0, tot - free_b)
            pct = round((used_b / tot) * 100.0, 2) if tot > 0 else 0.0
            mem_stats = MemoryStats(total_bytes=tot, available_bytes=free_b, used_bytes=used_b, usage_percent=pct)

        # Uptime
        uptime_m = metrics.get("windows_system_system_up_time")
        uptime_sec = float(uptime_m.samples[0].value) if uptime_m and uptime_m.samples else None

        hw_stats = HardwareStats(
            hostname=target.host,
            operating_system="windows",
        )

        canonical: Dict[str, Any] = {
            "cpu_utilization_percent": cpu_util_pct,
            "ram_total_bytes": mem_stats.total_bytes if mem_stats else None,
            "ram_used_bytes": mem_stats.used_bytes if mem_stats else None,
            "ram_available_bytes": mem_stats.available_bytes if mem_stats else None,
            "ram_utilization_percent": mem_stats.usage_percent if mem_stats else None,
            "system_uptime_seconds": uptime_sec,
            "system_hostname": target.host,
            "system_operating_system": "windows",
        }

        return MetricMappingResult(
            cpu=cpu_stats,
            memory=mem_stats,
            disk=None,
            network=None,
            hardware=hw_stats,
            canonical_metrics=canonical,
            system_uptime_seconds=uptime_sec,
            system_boot_time=None,
        )

