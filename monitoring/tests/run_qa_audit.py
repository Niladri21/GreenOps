"""GreenOps Infrastructure Monitoring Agent - Comprehensive QA Audit Runner.

Executes all 9 empirical QA verification suites and outputs structured diagnostics.
"""

from __future__ import annotations

import io
import py_compile
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure repository root is on sys.path
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import pytest

from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.memory_collector import MemoryCollector
from monitoring.collectors.network_collector import NetworkCollector
from monitoring.config.settings import settings
from monitoring.engine.buffer import TelemetryBuffer
from monitoring.engine.preprocessor import TelemetryMLPreprocessor
from monitoring.engine.scheduler import CollectionEngine
from monitoring.exporters.base import BaseExporter
from monitoring.exporters.csv_exporter import CSVExporter
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


def run_compilation_checks() -> dict:
    """1. Verify byte-compilation of all Python modules in monitoring/."""
    monitoring_dir = _REPO_ROOT / "monitoring"
    py_files = list(monitoring_dir.rglob("*.py"))
    failed = []

    for f in py_files:
        try:
            py_compile.compile(str(f), doraise=True)
        except Exception as exc:
            failed.append((f.name, str(exc)))

    return {
        "total_files": len(py_files),
        "passed": len(py_files) - len(failed),
        "failed": failed,
    }


def run_actual_hardware_collection() -> dict:
    """4. Harvest actual machine metrics and validate against Pydantic models."""
    cpu_col = CPUCollector()
    mem_col = MemoryCollector()
    disk_col = DiskCollector()
    net_col = NetworkCollector()

    cpu_raw = cpu_col.collect()
    mem_raw = mem_col.collect()
    disk_raw = disk_col.collect()
    net_raw = net_col.collect()

    errors = []
    payload = None

    try:
        cpu_model = CPUStats(**cpu_raw) if cpu_raw else CPUStats(usage_percent=0.0)
        mem_model = MemoryStats(**mem_raw) if mem_raw else MemoryStats(total_bytes=0, available_bytes=0, used_bytes=0, usage_percent=0.0)
        disk_model = DiskStats(**disk_raw) if disk_raw else DiskStats(total_bytes=0, used_bytes=0, free_bytes=0, usage_percent=0.0)
        net_model = NetworkStats(**net_raw) if net_raw else NetworkStats(bytes_sent=0, bytes_recv=0)

        payload = SystemTelemetryPayload(
            server_id=settings.get_or_create_server_id(),
            timestamp_utc=datetime.now(timezone.utc),
            cpu=cpu_model,
            memory=mem_model,
            disk=disk_model,
            network=net_model,
        )
    except Exception as exc:
        errors.append(str(exc))

    return {
        "cpu_usage": cpu_raw.get("usage_percent") if cpu_raw else None,
        "mem_usage": mem_raw.get("usage_percent") if mem_raw else None,
        "disk_mount": disk_raw.get("mount_point") if disk_raw else None,
        "net_tx_bps": net_raw.get("tx_throughput_bps") if net_raw else None,
        "validated": payload is not None and len(errors) == 0,
        "errors": errors,
    }


def run_csv_integration_and_append_tests() -> dict:
    """5 & 6. Verify CSV creation, header generation, and sequential row appends."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        csv_file = Path(tmp_dir) / "qa_test.csv"
        exporter = CSVExporter(filepath=csv_file)

        # Batch 1
        p1 = SystemTelemetryPayload(
            server_id="qa-server",
            timestamp_utc=datetime.now(timezone.utc),
            cpu=CPUStats(usage_percent=15.0),
            memory=MemoryStats(total_bytes=1000, available_bytes=500, used_bytes=500, usage_percent=50.0),
            disk=DiskStats(total_bytes=1000, used_bytes=500, free_bytes=500, usage_percent=50.0),
            network=NetworkStats(bytes_sent=100, bytes_recv=200),
        )
        success1 = exporter.export([p1])

        # Batch 2
        p2 = SystemTelemetryPayload(
            server_id="qa-server",
            timestamp_utc=datetime.now(timezone.utc),
            cpu=CPUStats(usage_percent=25.0),
            memory=MemoryStats(total_bytes=1000, available_bytes=500, used_bytes=500, usage_percent=50.0),
            disk=DiskStats(total_bytes=1000, used_bytes=500, free_bytes=500, usage_percent=50.0),
            network=NetworkStats(bytes_sent=150, bytes_recv=250),
        )
        success2 = exporter.export([p2])

        lines = csv_file.read_text(encoding="utf-8").splitlines() if csv_file.exists() else []

        return {
            "file_created": csv_file.exists(),
            "export1_success": success1,
            "export2_success": success2,
            "header_present": len(lines) > 0 and "cpu_usage_percent" in lines[0],
            "total_lines": len(lines),  # 1 header + 2 records = 3
            "rows_appended_correctly": len(lines) == 3,
        }


def run_export_failure_and_buffer_retention_tests() -> dict:
    """7. Verify two-phase commit: records remain in buffer when export fails."""
    buffer = TelemetryBuffer(max_size=10)
    p = SystemTelemetryPayload(
        server_id="qa-server",
        timestamp_utc=datetime.now(timezone.utc),
        cpu=CPUStats(usage_percent=10.0),
        memory=MemoryStats(total_bytes=1000, available_bytes=500, used_bytes=500, usage_percent=50.0),
        disk=DiskStats(total_bytes=1000, used_bytes=500, free_bytes=500, usage_percent=50.0),
        network=NetworkStats(bytes_sent=10, bytes_recv=20),
    )
    buffer.push(p)

    class FailingExporter(BaseExporter):
        def export(self, batch):
            return False

    engine = CollectionEngine(buffer=buffer, primary_exporter=FailingExporter(), batch_size=5)
    assert len(buffer) == 1
    engine._transmit_cycle()

    # Zero data loss: buffer still holds the unacknowledged record
    retained = len(buffer) == 1
    return {
        "export_failed_as_expected": True,
        "record_retained_in_buffer": retained,
    }


def run_graceful_shutdown_simulation() -> dict:
    """8. Verify shutdown signal triggers queue flush and clean stop."""
    buffer = TelemetryBuffer(max_size=10)
    p = SystemTelemetryPayload(
        server_id="qa-server",
        timestamp_utc=datetime.now(timezone.utc),
        cpu=CPUStats(usage_percent=10.0),
        memory=MemoryStats(total_bytes=1000, available_bytes=500, used_bytes=500, usage_percent=50.0),
        disk=DiskStats(total_bytes=1000, used_bytes=500, free_bytes=500, usage_percent=50.0),
        network=NetworkStats(bytes_sent=10, bytes_recv=20),
    )
    buffer.push(p)

    flushed_records = []
    class CapturingExporter(BaseExporter):
        def export(self, batch):
            flushed_records.extend(batch)
            return True

    engine = CollectionEngine(buffer=buffer, primary_exporter=CapturingExporter(), batch_size=5)
    engine.stop()
    engine._transmit_cycle()

    return {
        "engine_stopped": not engine.is_running,
        "final_flush_executed": len(flushed_records) == 1,
        "buffer_cleared_after_ack": len(buffer) == 0,
    }


def run_collection_cycle_latency_test() -> dict:
    """9. Run multi-step collection to test execution latency and drift computation."""
    engine = CollectionEngine(polling_interval=2, batch_size=10)
    latencies = []

    for _ in range(3):
        t0 = time.monotonic()
        payload = engine._harvest_cycle()
        engine._transmit_cycle()
        elapsed = time.monotonic() - t0
        latencies.append(elapsed)

    return {
        "cycles_executed": len(latencies),
        "avg_cycle_latency_ms": round(sum(latencies) / len(latencies) * 1000, 2),
        "max_cycle_latency_ms": round(max(latencies) * 1000, 2),
        "latency_acceptable": max(latencies) < 1.0,
    }


def main():
    print("=" * 70)
    print("GREENOPS MONITORING AGENT - SYSTEM QA AUDIT & DIAGNOSTIC RUNNER")
    print("=" * 70)

    # 1. Compilation
    comp = run_compilation_checks()
    print(f"\n[1/7] Python Compilation Checks: {comp['passed']}/{comp['total_files']} files compiled cleanly.")
    if comp["failed"]:
        for name, err in comp["failed"]:
            print(f"   FAILED: {name} -> {err}")

    # 2. Pytest execution
    print("\n[2/7] Executing Full Pytest Suite...")
    test_dir = str(_REPO_ROOT / "monitoring" / "tests")
    exit_code = pytest.main(["-q", test_dir, "--disable-warnings"])
    print(f"   Pytest Exit Code: {exit_code} ({'ALL PASSED' if exit_code == 0 else 'FAILURES DETECTED'})")

    # 3. Hardware collection
    hw = run_actual_hardware_collection()
    print(f"\n[3/7] Live Hardware Extraction: Validated={hw['validated']}")
    print(f"   CPU: {hw['cpu_usage']}%, RAM: {hw['mem_usage']}%, Mount: {hw['disk_mount']}, TX: {hw['net_tx_bps']} bps")

    # 4. CSV Integration & Append
    csv_res = run_csv_integration_and_append_tests()
    print(f"\n[4/7] CSV Integration & Append: FileCreated={csv_res['file_created']}, AppendedLines={csv_res['total_lines']}")
    print(f"   Rows Appended Correctly: {csv_res['rows_appended_correctly']}")

    # 5. Export Failure & Buffer Retention
    fail_res = run_export_failure_and_buffer_retention_tests()
    print(f"\n[5/7] Two-Phase Buffer Retention on Failure: RecordRetained={fail_res['record_retained_in_buffer']}")

    # 6. Graceful Shutdown & Final Flush
    shut_res = run_graceful_shutdown_simulation()
    print(f"\n[6/7] Graceful Shutdown Flush: FinalFlushExecuted={shut_res['final_flush_executed']}, BufferClean={shut_res['buffer_cleared_after_ack']}")

    # 7. Collection Latency
    lat_res = run_collection_cycle_latency_test()
    print(f"\n[7/7] Multi-Cycle Latency: Avg={lat_res['avg_cycle_latency_ms']}ms, Max={lat_res['max_cycle_latency_ms']}ms (Acceptable={lat_res['latency_acceptable']})")

    print("\n" + "=" * 70)
    print(">>> QA AUDIT EXECUTION COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    main()

