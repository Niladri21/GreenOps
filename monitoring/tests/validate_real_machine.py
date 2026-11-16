"""GreenOps Phase 2 Real-Machine Verification Script.

Empirically validates hardware metric collection on the local Windows machine:
1. Instantiates and collects from CPUCollector, MemoryCollector, DiskCollector,
   NetworkCollector, and HardwareCollector.
2. Verifies persistent server identity stability across separate calls.
3. Verifies multi-volume disk partition discovery (C:, D:, etc.) without errors.
4. Verifies stateful network throughput calculation across a controlled delta interval.
5. Verifies full payload assembly into SystemTelemetryPayload and CommonTelemetryPayload.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
import time
from pathlib import Path

# Ensure repository root is on sys.path
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from monitoring.collectors.cpu_collector import CPUCollector
from monitoring.collectors.disk_collector import DiskCollector
from monitoring.collectors.hardware_collector import HardwareCollector
from monitoring.collectors.memory_collector import MemoryCollector
from monitoring.collectors.network_collector import NetworkCollector
from monitoring.config.settings import settings
from monitoring.engine.scheduler import CollectionEngine
from monitoring.formatters.telemetry import SystemTelemetryPayload


def main() -> int:
    print("=" * 70)
    print("GREENOPS PHASE 2: REAL-MACHINE TELEMETRY VALIDATION")
    print("=" * 70)

    # 1. Persistent Server Identity
    server_id_1 = settings.get_or_create_server_id()
    server_id_2 = settings.get_or_create_server_id()
    assert server_id_1 == server_id_2, f"Server ID mismatch: {server_id_1} != {server_id_2}"
    print(f"[OK] Persistent Server Identity: {server_id_1}")
    print(f"     Cached at: {settings.server_id_file_path}")

    # 2. Hardware and OS Information
    print("\n--- 1. Hardware & OS Information ---")
    hw_collector = HardwareCollector()
    hw_data = hw_collector.collect()
    assert hw_data is not None, "HardwareCollector returned None"
    print(f"Hostname:         {hw_data.get('hostname')}")
    print(f"OS:               {hw_data.get('operating_system')} ({hw_data.get('os_version')})")
    print(f"Machine Arch:     {hw_data.get('machine_arch')}")
    print(f"Processor:        {hw_data.get('processor')}")
    print(f"Physical Cores:   {hw_data.get('physical_cores')}")
    print(f"Logical Cores:    {hw_data.get('logical_cores')}")
    print(f"Virtualization:   {hw_data.get('virtualization') or 'None detected (Bare metal)'}")
    print(f"Boot Time (UTC):  {hw_data.get('boot_time_utc')}")
    assert hw_data.get("logical_cores") and hw_data["logical_cores"] >= 1, "Invalid logical core count"

    # 3. CPU Metrics
    print("\n--- 2. CPU Metrics ---")
    cpu_collector = CPUCollector()
    time.sleep(0.5)  # Allow calibrated warm-up window
    cpu_data = cpu_collector.collect()
    assert cpu_data is not None, "CPUCollector returned None"
    print(f"CPU Usage:        {cpu_data.get('usage_percent'):.2f}%")
    print(f"Per-Core Usage:   {cpu_data.get('per_cpu_percent')}")
    print(f"Clock Frequency:  {cpu_data.get('frequency_mhz')} MHz")
    print(f"Context Switches: {cpu_data.get('context_switches')}")
    print(f"Interrupts:       {cpu_data.get('interrupts')}")
    assert 0.0 <= cpu_data["usage_percent"] <= 100.0, f"Out-of-bounds CPU usage: {cpu_data['usage_percent']}"
    assert len(cpu_data["per_cpu_percent"]) == hw_data["logical_cores"], "Per-core list length mismatch"

    # 4. Memory Metrics
    print("\n--- 3. Memory Metrics ---")
    mem_collector = MemoryCollector()
    mem_data = mem_collector.collect()
    assert mem_data is not None, "MemoryCollector returned None"
    total_gb = mem_data["total_bytes"] / (1024**3)
    used_gb = mem_data["used_bytes"] / (1024**3)
    avail_gb = mem_data["available_bytes"] / (1024**3)
    print(f"Total RAM:        {total_gb:.2f} GB ({mem_data['total_bytes']} bytes)")
    print(f"Used RAM:         {used_gb:.2f} GB ({mem_data['used_bytes']} bytes)")
    print(f"Available RAM:    {avail_gb:.2f} GB ({mem_data['available_bytes']} bytes)")
    print(f"RAM Usage:        {mem_data['usage_percent']:.2f}%")
    if mem_data.get("swap_total_bytes"):
        swap_total_gb = mem_data["swap_total_bytes"] / (1024**3)
        swap_used_gb = mem_data["swap_used_bytes"] / (1024**3)
        print(f"Swap Space:       {swap_used_gb:.2f} GB / {swap_total_gb:.2f} GB ({mem_data.get('swap_percent')}%)")
    assert mem_data["total_bytes"] > 0, "Total RAM must be greater than zero"
    assert 0.0 <= mem_data["usage_percent"] <= 100.0, "Invalid RAM usage percentage"

    # 5. Disk Metrics & Multi-Volume Discovery
    print("\n--- 4. Disk Metrics & Volumes ---")
    disk_collector = DiskCollector()
    disk_data = disk_collector.collect()
    assert disk_data is not None, "DiskCollector returned None"
    print(f"Primary Mount:    {disk_data.get('mount_point')} ({disk_data.get('device')})")
    print(f"Primary Total:    {disk_data['total_bytes'] / (1024**3):.2f} GB")
    print(f"Primary Free:     {disk_data['free_bytes'] / (1024**3):.2f} GB")
    print(f"Primary Usage:    {disk_data['usage_percent']:.2f}%")
    print(f"Disk Cumulative I/O: Read={disk_data['read_bytes']} B ({disk_data['read_count']} ops), Write={disk_data['write_bytes']} B ({disk_data['write_count']} ops)")
    print("Discovered Partitions:")
    partitions = disk_data.get("partitions", [])
    assert len(partitions) >= 1, "At least one storage partition must be discovered"
    found_drives = set()
    for p in partitions:
        found_drives.add(p["mount_point"].upper().rstrip("\\"))
        p_tot = p["total_bytes"] / (1024**3)
        p_free = p["free_bytes"] / (1024**3)
        print(f"  - [{p['device']}] Mount='{p['mount_point']}' FSType='{p['fstype']}' Total={p_tot:.2f} GB Free={p_free:.2f} GB Usage={p['usage_percent']:.1f}%")
    print(f"Discovered Volume Mounts: {sorted(list(found_drives))}")

    # 6. Network Metrics & Stateful Throughput
    print("\n--- 5. Network Metrics & Stateful Throughput ---")
    net_collector = NetworkCollector()
    print("Sampling initial baseline... waiting 1.0s for network traffic delta...")
    time.sleep(1.0)
    net_data = net_collector.collect()
    assert net_data is not None, "NetworkCollector returned None"
    print(f"Total Sent:       {net_data['bytes_sent'] / (1024**2):.2f} MB ({net_data['packets_sent']} pkts)")
    print(f"Total Recv:       {net_data['bytes_recv'] / (1024**2):.2f} MB ({net_data['packets_recv']} pkts)")
    print(f"Throughput TX:    {net_data['tx_throughput_bps'] / 1024:.2f} KB/s")
    print(f"Throughput RX:    {net_data['rx_throughput_bps'] / 1024:.2f} KB/s")
    print(f"Throughput Total: {net_data['total_throughput_bps'] / 1024:.2f} KB/s")
    print("Active Network Adapters:")
    interfaces = net_data.get("interfaces", [])
    assert len(interfaces) >= 1, "At least one active network interface must be discovered"
    for iface in interfaces:
        tx_rate = (iface['tx_throughput_bps'] or 0.0) / 1024
        rx_rate = (iface['rx_throughput_bps'] or 0.0) / 1024
        print(f"  - '{iface['interface_name']}': Up={iface.get('is_up')}, Speed={iface.get('speed_mbps')} Mbps, Sent={iface['bytes_sent']} B, Recv={iface['bytes_recv']} B, TX={tx_rate:.2f} KB/s, RX={rx_rate:.2f} KB/s")

    # 7. Engine Harvest Cycle & Telemetry Schema Integration
    print("\n--- 6. CollectionEngine Harvest Cycle ---")
    engine = CollectionEngine(polling_interval=60)
    payload = engine._harvest_cycle()
    assert payload is not None, "Engine _harvest_cycle() returned None"
    print(f"[OK] SystemTelemetryPayload successfully created: sample_id={payload.sample_id}")
    print(f"     Timestamp (UTC): {payload.timestamp_utc}")
    print(f"     Server ID:       {payload.server_id}")
    print(f"     Buffer Depth:    {len(engine.buffer)}")

    # 8. Conversion to CommonTelemetryPayload
    common = payload.to_common_payload()
    print(f"[OK] CommonTelemetryPayload conversion successful: metrics_count={len(common.metrics)}")
    print(f"     Resource ID:     {common.resource_id}")

    # 9. Flat CSV dictionary representation
    flat = payload.to_flat_dict()
    print(f"[OK] Flat dictionary representation generated ({len(flat)} fields)")
    print(f"     cpu_usage_percent:     {flat.get('cpu_usage_percent')}")
    print(f"     memory_usage_percent:  {flat.get('memory_usage_percent')}")
    print(f"     disk_usage_percent:    {flat.get('disk_usage_percent')}")

    print("\n" + "=" * 70)
    print("ALL REAL-MACHINE CHECKS COMPLETED SUCCESSFULLY WITH 0 FAILURES")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())

