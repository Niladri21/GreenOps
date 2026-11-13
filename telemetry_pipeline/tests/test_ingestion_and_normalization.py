"""Tests for Telemetry Ingestion and Normalization engines."""

import json
from datetime import datetime, timezone
import pytest

from telemetry_pipeline.ingestion.telemetry_ingestion import TelemetryIngestor
from telemetry_pipeline.normalization.normalizer import TelemetryNormalizer


@pytest.fixture
def sample_section6_payload():
    """Sample telemetry payload matching Section 6 Monitoring Agent contract."""
    return {
        "agent_id": "srv-agent-001",
        "hostname": "prod-node-01",
        "timestamp": "2026-11-13T10:00:00Z",
        "agent_version": "1.0.0",
        "system": {
            "operating_system": "windows",
            "architecture": "AMD64",
            "uptime_seconds": 86400.0,
        },
        "cpu": {
            "utilization_percent": 42.5,
            "physical_cores": 8,
            "logical_cores": 16,
            "frequency_current_mhz": 3200.0,
        },
        "memory": {
            "total_bytes": 17179869184,
            "used_bytes": 8589934592,
            "available_bytes": 8589934592,
            "utilization_percent": 50.0,
            "swap_total_bytes": 4294967296,
            "swap_used_bytes": 1073741824,
            "swap_percent": 25.0,
        },
        "disk": {
            "total_bytes": 512110190592,
            "used_bytes": 256055095296,
            "free_bytes": 256055095296,
            "utilization_percent": 50.0,
            "read_bytes_per_sec": 1048576.0,
            "write_bytes_per_sec": 2097152.0,
            "read_count": 1500,
            "write_count": 3200,
        },
        "network": {
            "rx_throughput_bps": 5242880.0,
            "tx_throughput_bps": 1048576.0,
            "bytes_recv": 50000000,
            "bytes_sent": 25000000,
            "packets_recv": 45000,
            "packets_sent": 30000,
            "err_in": 0,
            "err_out": 0,
            "drop_in": 0,
            "drop_out": 0,
        },
    }


def test_ingestion_single_valid_record(sample_section6_payload):
    ingestor = TelemetryIngestor()
    res = ingestor.ingest_single(sample_section6_payload)
    assert res.valid_count == 1
    assert res.rejected_count == 0
    assert res.success_rate == 1.0
    assert res.valid_records[0]["agent_id"] == "srv-agent-001"


def test_ingestion_corrupted_item_quarantine(sample_section6_payload):
    ingestor = TelemetryIngestor()
    batch = [
        sample_section6_payload,
        "not-a-valid-json-string{",
        None,
        {"some_random_key": 123},  # lacks id and timestamp
    ]
    res = ingestor.ingest_batch(batch)
    assert res.valid_count == 1
    assert res.rejected_count == 3
    assert len(res.rejected_records) == 3
    assert res.rejected_records[0].error_type in ["JSONDecodeError", "ValueError"]


def test_normalization_section6_cpu_and_memory(sample_section6_payload):
    normalizer = TelemetryNormalizer()
    norm = normalizer.normalize_record(sample_section6_payload)

    assert norm["resource_id"] == "srv-agent-001"
    assert norm["cpu_utilization_percent"] == 42.5
    assert norm["cpu_physical_cores"] == 8
    assert norm["cpu_logical_cores"] == 16
    assert norm["cpu_frequency_mhz"] == 3200.0

    assert norm["memory_total_bytes"] == 17179869184
    assert norm["memory_utilization_percent"] == 50.0
    assert norm["swap_utilization_percent"] == 25.0


def test_normalization_section6_disk_and_network(sample_section6_payload):
    normalizer = TelemetryNormalizer()
    norm = normalizer.normalize_record(sample_section6_payload)

    assert norm["disk_total_bytes"] == 512110190592
    assert norm["disk_utilization_percent"] == 50.0
    assert norm["disk_read_bytes_per_sec"] == 1048576.0

    assert norm["network_download_bytes_per_sec"] == 5242880.0
    assert norm["network_upload_bytes_per_sec"] == 1048576.0
    assert norm["network_in_bytes"] == 50000000


def test_normalization_common_telemetry_payload():
    common = {
        "resource_id": "i-0abcdef1234567890",
        "timestamp": "2026-11-13T12:30:00Z",
        "source": "aws_cloudwatch",
        "metrics": {
            "cpu_utilization_percent": 33.3,
            "memory_total_bytes": 8589934592,
            "memory_utilization_percent": 75.0,
            "disk_total_bytes": 107374182400,
            "disk_utilization_percent": 45.0,
            "network_download_bytes_per_sec": 204800.0,
            "network_upload_bytes_per_sec": 102400.0,
        },
    }
    normalizer = TelemetryNormalizer()
    norm = normalizer.normalize_record(common)

    assert norm["resource_id"] == "i-0abcdef1234567890"
    assert norm["cpu_utilization_percent"] == 33.3
    assert norm["memory_utilization_percent"] == 75.0
    assert norm["network_download_bytes_per_sec"] == 204800.0


def test_normalization_backend_mbps_conversion():
    backend_rec = {
        "server_id": "srv-db-01",
        "timestamp": "2026-11-13T14:00:00Z",
        "cpu_usage": 80.0,
        "memory_usage": 90.0,
        "disk_usage": 60.0,
        "network_upload_mbps": 10.0,  # 10 Mbps = 1,250,000 bytes/sec
        "network_download_mbps": 20.0,  # 20 Mbps = 2,500,000 bytes/sec
    }
    normalizer = TelemetryNormalizer()
    norm = normalizer.normalize_record(backend_rec)

    assert norm["resource_id"] == "srv-db-01"
    assert norm["cpu_utilization_percent"] == 80.0
    assert norm["network_upload_bytes_per_sec"] == 1250000.0
    assert norm["network_download_bytes_per_sec"] == 2500000.0


def test_normalization_timestamp_handling():
    normalizer = TelemetryNormalizer()

    # ISO string with Z
    res1 = normalizer.normalize_record({"resource_id": "r1", "timestamp": "2026-11-13T10:00:00Z"})
    assert res1["timestamp_utc"].tzinfo is not None

    # Epoch timestamp
    res2 = normalizer.normalize_record({"resource_id": "r2", "timestamp": 1794564000.0})
    assert isinstance(res2["timestamp_utc"], datetime)

    # Naive datetime
    naive = datetime(2026, 11, 13, 10, 0, 0)
    res3 = normalizer.normalize_record({"resource_id": "r3", "timestamp": naive})
    assert res3["timestamp_utc"].tzinfo == timezone.utc
