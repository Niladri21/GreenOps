"""Telemetry Normalization Engine for GreenOps.

Converts heterogeneous raw telemetry representations (Section 6 agent JSON,
CommonTelemetryPayload, Backend schemas, and CSV exports) into a standardized,
flat, canonical schema with uniform metric names, standard units, and UTC timestamps.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union
import dateutil.parser
import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.telemetry_pipeline.normalization")


class TelemetryNormalizer:
    """Transforms multi-source infrastructure telemetry into canonical flat representation."""

    # Canonical column naming constants
    RESOURCE_ID = "resource_id"
    TIMESTAMP_UTC = "timestamp_utc"

    CPU_UTIL = "cpu_utilization_percent"
    CPU_PHYSICAL_CORES = "cpu_physical_cores"
    CPU_LOGICAL_CORES = "cpu_logical_cores"
    CPU_FREQ_MHZ = "cpu_frequency_mhz"

    MEM_TOTAL_BYTES = "memory_total_bytes"
    MEM_USED_BYTES = "memory_used_bytes"
    MEM_AVAILABLE_BYTES = "memory_available_bytes"
    MEM_UTIL_PERCENT = "memory_utilization_percent"
    SWAP_TOTAL_BYTES = "swap_total_bytes"
    SWAP_USED_BYTES = "swap_used_bytes"
    SWAP_UTIL_PERCENT = "swap_utilization_percent"

    DISK_TOTAL_BYTES = "disk_total_bytes"
    DISK_USED_BYTES = "disk_used_bytes"
    DISK_FREE_BYTES = "disk_free_bytes"
    DISK_UTIL_PERCENT = "disk_utilization_percent"
    DISK_READ_BYTES_SEC = "disk_read_bytes_per_sec"
    DISK_WRITE_BYTES_SEC = "disk_write_bytes_per_sec"
    DISK_READ_OPS = "disk_read_ops"
    DISK_WRITE_OPS = "disk_write_ops"

    NET_DOWNLOAD_BYTES_SEC = "network_download_bytes_per_sec"
    NET_UPLOAD_BYTES_SEC = "network_upload_bytes_per_sec"
    NET_BYTES_RECV = "network_in_bytes"
    NET_BYTES_SENT = "network_out_bytes"
    NET_PACKETS_RECV = "network_packets_received"
    NET_PACKETS_SENT = "network_packets_sent"
    NET_ERR_IN = "network_errors_in"
    NET_ERR_OUT = "network_errors_out"
    NET_DROP_IN = "network_dropped_in"
    NET_DROP_OUT = "network_dropped_out"

    SYS_UPTIME = "system_uptime_seconds"
    SYS_HOSTNAME = "system_hostname"
    SYS_OS = "system_operating_system"
    SYS_ARCH = "system_architecture"
    AGENT_VERSION = "agent_version"

    def normalize_record(self, raw: Mapping[str, Any]) -> Dict[str, Any]:
        """Normalize a single raw telemetry mapping into canonical flat format."""
        if not isinstance(raw, Mapping):
            raise TypeError(f"Expected mapping, got {type(raw).__name__}")

        normalized: Dict[str, Any] = {}

        # 1. Resolve canonical resource_id
        res_id = (
            raw.get("resource_id")
            or raw.get("agent_id")
            or raw.get("server_id")
            or raw.get("node_id")
            or raw.get("hostname")
            or (raw.get("system", {}).get("hostname") if isinstance(raw.get("system"), dict) else None)
        )
        if not res_id:
            res_id = "unknown_resource"
        normalized[self.RESOURCE_ID] = str(res_id).strip()

        # 2. Normalize Timestamp to UTC datetime and ISO string
        ts_raw = (
            raw.get("timestamp")
            or raw.get("timestamp_utc")
            or raw.get("collected_at")
            or raw.get("created_at")
        )
        normalized[self.TIMESTAMP_UTC] = self._normalize_timestamp(ts_raw)

        # 3. Handle Nested Section 6 Payload (agent_id, cpu, memory, disk, network, system)
        if "cpu" in raw or "memory" in raw or "disk" in raw or "network" in raw:
            self._extract_nested_section6(raw, normalized)
        # 4. Handle CommonTelemetryPayload format (metrics dict inside payload)
        elif "metrics" in raw and isinstance(raw["metrics"], dict):
            self._extract_common_metrics(raw["metrics"], normalized)
        # 5. Handle Backend or Flat format
        else:
            self._extract_flat_metrics(raw, normalized)

        # 6. Extract System / Hardware metadata
        self._extract_system_metadata(raw, normalized)

        return normalized

    def normalize_batch(self, records: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
        """Normalize a sequence of raw records into a validated Pandas DataFrame."""
        if not records:
            return pd.DataFrame()

        rows = [self.normalize_record(r) for r in records]
        df = pd.DataFrame(rows)

        # Sort chronologically per resource
        sort_cols = [c for c in [self.RESOURCE_ID, self.TIMESTAMP_UTC] if c in df.columns]
        if sort_cols:
            df = df.sort_values(by=sort_cols).reset_index(drop=True)

        return df

    def _normalize_timestamp(self, ts_raw: Any) -> datetime:
        """Parse arbitrary timestamp representation into timezone-aware UTC datetime."""
        if ts_raw is None:
            return datetime.now(timezone.utc)

        if isinstance(ts_raw, datetime):
            if ts_raw.tzinfo is None:
                return ts_raw.replace(tzinfo=timezone.utc)
            return ts_raw.astimezone(timezone.utc)

        if isinstance(ts_raw, (int, float)):
            # Epoch timestamp (check if seconds or milliseconds)
            val = float(ts_raw)
            if val > 1e11:  # milliseconds
                val = val / 1000.0
            return datetime.fromtimestamp(val, tz=timezone.utc)

        if isinstance(ts_raw, str):
            clean_str = ts_raw.strip()
            try:
                dt = dateutil.parser.isoparse(clean_str)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                pass

            try:
                dt = datetime.fromisoformat(clean_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                logger.warning("Unparseable timestamp string '%s', falling back to current UTC.", clean_str)
                return datetime.now(timezone.utc)

        return datetime.now(timezone.utc)

    def _extract_nested_section6(self, raw: Mapping[str, Any], out: Dict[str, Any]) -> None:
        """Extract metrics from Section 6 agent dictionary."""
        # CPU
        cpu = raw.get("cpu", {})
        if isinstance(cpu, dict):
            out[self.CPU_UTIL] = self._safe_float(cpu.get("utilization_percent", cpu.get("usage_percent")))
            out[self.CPU_PHYSICAL_CORES] = self._safe_int(cpu.get("physical_cores"))
            out[self.CPU_LOGICAL_CORES] = self._safe_int(cpu.get("logical_cores"))
            out[self.CPU_FREQ_MHZ] = self._safe_float(cpu.get("frequency_current_mhz", cpu.get("frequency_mhz")))

        # Memory
        mem = raw.get("memory", {})
        if isinstance(mem, dict):
            out[self.MEM_TOTAL_BYTES] = self._safe_int(mem.get("total_bytes"))
            out[self.MEM_USED_BYTES] = self._safe_int(mem.get("used_bytes"))
            out[self.MEM_AVAILABLE_BYTES] = self._safe_int(mem.get("available_bytes"))
            out[self.MEM_UTIL_PERCENT] = self._safe_float(mem.get("utilization_percent", mem.get("usage_percent")))
            out[self.SWAP_TOTAL_BYTES] = self._safe_int(mem.get("swap_total_bytes"))
            out[self.SWAP_USED_BYTES] = self._safe_int(mem.get("swap_used_bytes"))
            out[self.SWAP_UTIL_PERCENT] = self._safe_float(mem.get("swap_percent", mem.get("swap_utilization_percent")))

        # Disk
        disk = raw.get("disk", {})
        if isinstance(disk, dict):
            out[self.DISK_TOTAL_BYTES] = self._safe_int(disk.get("total_bytes"))
            out[self.DISK_USED_BYTES] = self._safe_int(disk.get("used_bytes"))
            out[self.DISK_FREE_BYTES] = self._safe_int(disk.get("free_bytes"))
            out[self.DISK_UTIL_PERCENT] = self._safe_float(disk.get("utilization_percent", disk.get("usage_percent")))
            out[self.DISK_READ_BYTES_SEC] = self._safe_float(disk.get("read_bytes_per_sec", disk.get("read_bytes")))
            out[self.DISK_WRITE_BYTES_SEC] = self._safe_float(disk.get("write_bytes_per_sec", disk.get("write_bytes")))
            out[self.DISK_READ_OPS] = self._safe_int(disk.get("read_count", disk.get("read_ops")))
            out[self.DISK_WRITE_OPS] = self._safe_int(disk.get("write_count", disk.get("write_ops")))

        # Network
        net = raw.get("network", {})
        if isinstance(net, dict):
            out[self.NET_DOWNLOAD_BYTES_SEC] = self._safe_float(
                net.get("rx_throughput_bps", net.get("download_bytes_per_sec", net.get("download_throughput_bps")))
            )
            out[self.NET_UPLOAD_BYTES_SEC] = self._safe_float(
                net.get("tx_throughput_bps", net.get("upload_bytes_per_sec", net.get("upload_throughput_bps")))
            )
            out[self.NET_BYTES_RECV] = self._safe_int(net.get("bytes_recv", net.get("in_bytes")))
            out[self.NET_BYTES_SENT] = self._safe_int(net.get("bytes_sent", net.get("out_bytes")))
            out[self.NET_PACKETS_RECV] = self._safe_int(net.get("packets_recv", net.get("packets_received")))
            out[self.NET_PACKETS_SENT] = self._safe_int(net.get("packets_sent"))
            out[self.NET_ERR_IN] = self._safe_int(net.get("err_in", net.get("errors_in")))
            out[self.NET_ERR_OUT] = self._safe_int(net.get("err_out", net.get("errors_out")))
            out[self.NET_DROP_IN] = self._safe_int(net.get("drop_in", net.get("dropped_in")))
            out[self.NET_DROP_OUT] = self._safe_int(net.get("drop_out", net.get("dropped_out")))

    def _extract_common_metrics(self, metrics: Mapping[str, Any], out: Dict[str, Any]) -> None:
        """Extract metrics from CommonTelemetryPayload metrics dictionary."""
        # CPU
        out[self.CPU_UTIL] = self._safe_float(metrics.get("cpu_utilization_percent", metrics.get("cpu_percent")))
        out[self.CPU_PHYSICAL_CORES] = self._safe_int(metrics.get("cpu_physical_cores"))
        out[self.CPU_LOGICAL_CORES] = self._safe_int(metrics.get("cpu_logical_cores"))
        out[self.CPU_FREQ_MHZ] = self._safe_float(metrics.get("cpu_frequency_mhz"))

        # Memory
        out[self.MEM_TOTAL_BYTES] = self._safe_int(metrics.get("memory_total_bytes", metrics.get("ram_total_bytes")))
        out[self.MEM_USED_BYTES] = self._safe_int(metrics.get("memory_used_bytes", metrics.get("ram_used_bytes")))
        out[self.MEM_AVAILABLE_BYTES] = self._safe_int(metrics.get("memory_available_bytes", metrics.get("ram_available_bytes")))
        out[self.MEM_UTIL_PERCENT] = self._safe_float(metrics.get("memory_utilization_percent", metrics.get("ram_utilization_percent")))

        # Disk
        out[self.DISK_TOTAL_BYTES] = self._safe_int(metrics.get("disk_total_bytes"))
        out[self.DISK_USED_BYTES] = self._safe_int(metrics.get("disk_used_bytes"))
        out[self.DISK_FREE_BYTES] = self._safe_int(metrics.get("disk_free_bytes"))
        out[self.DISK_UTIL_PERCENT] = self._safe_float(metrics.get("disk_utilization_percent"))
        out[self.DISK_READ_BYTES_SEC] = self._safe_float(metrics.get("disk_read_bytes_per_sec", metrics.get("disk_read_bytes")))
        out[self.DISK_WRITE_BYTES_SEC] = self._safe_float(metrics.get("disk_write_bytes_per_sec", metrics.get("disk_write_bytes")))

        # Network
        out[self.NET_DOWNLOAD_BYTES_SEC] = self._safe_float(metrics.get("network_download_bytes_per_sec", metrics.get("rx_throughput_bps")))
        out[self.NET_UPLOAD_BYTES_SEC] = self._safe_float(metrics.get("network_upload_bytes_per_sec", metrics.get("tx_throughput_bps")))
        out[self.NET_BYTES_RECV] = self._safe_int(metrics.get("network_in_bytes", metrics.get("network_bytes_received_total")))
        out[self.NET_BYTES_SENT] = self._safe_int(metrics.get("network_out_bytes", metrics.get("network_bytes_sent_total")))

    def _extract_flat_metrics(self, raw: Mapping[str, Any], out: Dict[str, Any]) -> None:
        """Extract metrics from flat schema (e.g. backend or CSV)."""
        # CPU
        out[self.CPU_UTIL] = self._safe_float(
            raw.get("cpu_utilization_percent", raw.get("cpu_usage", raw.get("cpu_percent")))
        )
        out[self.CPU_PHYSICAL_CORES] = self._safe_int(raw.get("cpu_physical_cores"))
        out[self.CPU_LOGICAL_CORES] = self._safe_int(raw.get("cpu_logical_cores"))
        out[self.CPU_FREQ_MHZ] = self._safe_float(raw.get("cpu_frequency_mhz"))

        # Memory
        out[self.MEM_TOTAL_BYTES] = self._safe_int(raw.get("memory_total_bytes", raw.get("ram_total_bytes")))
        out[self.MEM_USED_BYTES] = self._safe_int(raw.get("memory_used_bytes", raw.get("ram_used_bytes")))
        out[self.MEM_AVAILABLE_BYTES] = self._safe_int(raw.get("memory_available_bytes", raw.get("ram_available_bytes")))
        out[self.MEM_UTIL_PERCENT] = self._safe_float(
            raw.get("memory_utilization_percent", raw.get("memory_usage", raw.get("ram_utilization_percent")))
        )

        # Disk
        out[self.DISK_TOTAL_BYTES] = self._safe_int(raw.get("disk_total_bytes"))
        out[self.DISK_USED_BYTES] = self._safe_int(raw.get("disk_used_bytes"))
        out[self.DISK_FREE_BYTES] = self._safe_int(raw.get("disk_free_bytes"))
        out[self.DISK_UTIL_PERCENT] = self._safe_float(
            raw.get("disk_utilization_percent", raw.get("disk_usage", raw.get("disk_percent")))
        )
        out[self.DISK_READ_BYTES_SEC] = self._safe_float(raw.get("disk_read_bytes_per_sec", raw.get("disk_read_bytes")))
        out[self.DISK_WRITE_BYTES_SEC] = self._safe_float(raw.get("disk_write_bytes_per_sec", raw.get("disk_write_bytes")))

        # Network (handle Mbps from backend vs bps)
        upload_mbps = raw.get("network_upload_mbps", raw.get("upload_mbps"))
        download_mbps = raw.get("network_download_mbps", raw.get("download_mbps"))

        if upload_mbps is not None:
            # 1 Mbps = 125,000 bytes/sec
            out[self.NET_UPLOAD_BYTES_SEC] = self._safe_float(upload_mbps) * 125000.0 if self._safe_float(upload_mbps) is not None else None
        else:
            out[self.NET_UPLOAD_BYTES_SEC] = self._safe_float(raw.get("network_upload_bytes_per_sec", raw.get("network_tx_throughput_bps")))

        if download_mbps is not None:
            out[self.NET_DOWNLOAD_BYTES_SEC] = self._safe_float(download_mbps) * 125000.0 if self._safe_float(download_mbps) is not None else None
        else:
            out[self.NET_DOWNLOAD_BYTES_SEC] = self._safe_float(raw.get("network_download_bytes_per_sec", raw.get("network_rx_throughput_bps")))

    def _extract_system_metadata(self, raw: Mapping[str, Any], out: Dict[str, Any]) -> None:
        """Extract hardware and operating system metadata."""
        sys_dict = raw.get("system", {}) if isinstance(raw.get("system"), dict) else {}

        out[self.SYS_HOSTNAME] = raw.get("hostname") or sys_dict.get("hostname") or raw.get("resource_name")
        out[self.SYS_OS] = (
            raw.get("operating_system")
            or sys_dict.get("operating_system")
            or sys_dict.get("os")
            or raw.get("system_operating_system")
        )
        out[self.SYS_ARCH] = raw.get("architecture") or sys_dict.get("architecture") or sys_dict.get("machine")
        out[self.SYS_UPTIME] = self._safe_float(raw.get("uptime_seconds") or sys_dict.get("uptime_seconds"))
        out[self.AGENT_VERSION] = raw.get("agent_version") or sys_dict.get("agent_version") or "1.0.0"

    @staticmethod
    def _safe_float(val: Any) -> Optional[float]:
        """Convert value to finite float or None."""
        if val is None or isinstance(val, bool):
            return None
        try:
            f = float(val)
            if np.isnan(f) or np.isinf(f):
                return None
            return f
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _safe_int(val: Any) -> Optional[int]:
        """Convert value to int or None."""
        if val is None or isinstance(val, bool):
            return None
        try:
            f = float(val)
            if np.isnan(f) or np.isinf(f):
                return None
            return int(f)
        except (ValueError, TypeError):
            return None
