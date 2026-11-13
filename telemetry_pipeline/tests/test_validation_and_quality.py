"""Tests for Schema Validation and Data Quality engines."""

from datetime import datetime, timezone
import pandas as pd
import pytest

from telemetry_pipeline.validation.data_quality import DataQualityEngine
from telemetry_pipeline.validation.schema_validator import SchemaValidator


def test_schema_validator_valid_record():
    validator = SchemaValidator()
    rec = {
        "resource_id": "srv-101",
        "timestamp_utc": datetime.now(timezone.utc),
        "cpu_utilization_percent": 45.0,
        "memory_utilization_percent": 60.0,
        "disk_utilization_percent": 70.0,
        "network_download_bytes_per_sec": 10000.0,
    }
    is_valid, clean_rec, err = validator.validate_record(rec)
    assert is_valid is True
    assert err is None
    assert clean_rec["cpu_utilization_percent"] == 45.0


def test_schema_validator_rejects_impossible_percentage():
    validator = SchemaValidator()
    rec = {
        "resource_id": "srv-101",
        "timestamp_utc": datetime.now(timezone.utc),
        "cpu_utilization_percent": 150.0,  # Impossible > 100%
    }
    is_valid, clean_rec, err = validator.validate_record(rec)
    assert is_valid is False
    assert "cpu_utilization_percent" in str(err)


def test_schema_validator_rejects_negative_counters():
    validator = SchemaValidator()
    rec = {
        "resource_id": "srv-101",
        "timestamp_utc": datetime.now(timezone.utc),
        "memory_total_bytes": -500,  # Impossible negative capacity
    }
    is_valid, clean_rec, err = validator.validate_record(rec)
    assert is_valid is False
    assert "memory_total_bytes" in str(err)


def test_data_quality_duplicate_detection_and_cleaning():
    engine = DataQualityEngine()
    now = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)
    df = pd.DataFrame([
        {"resource_id": "r1", "timestamp_utc": now, "cpu_utilization_percent": 10.0},
        {"resource_id": "r1", "timestamp_utc": now, "cpu_utilization_percent": 15.0},  # Duplicate
        {"resource_id": "r2", "timestamp_utc": now, "cpu_utilization_percent": 20.0},
    ])

    report = engine.audit(df)
    assert report.duplicate_records_count == 2
    assert report.quality_score < 1.0

    cleaned, clean_report = engine.clean(df, deduplicate=True, keep_duplicate="last")
    assert len(cleaned) == 2
    assert cleaned.iloc[0]["cpu_utilization_percent"] == 15.0  # kept last


def test_data_quality_impossible_value_masking():
    from datetime import timedelta
    engine = DataQualityEngine()
    now = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)
    t2 = now + timedelta(seconds=5)
    df = pd.DataFrame([
        {"resource_id": "r1", "timestamp_utc": now, "cpu_utilization_percent": 120.0, "memory_used_bytes": -100},
        {"resource_id": "r1", "timestamp_utc": t2, "cpu_utilization_percent": 50.0, "memory_used_bytes": 1024},
    ])

    cleaned, report = engine.clean(df, mask_impossible=True)
    assert pd.isna(cleaned.loc[0, "cpu_utilization_percent"])
    assert pd.isna(cleaned.loc[0, "memory_used_bytes"])
    assert cleaned.loc[1, "cpu_utilization_percent"] == 50.0
    assert cleaned.loc[1, "memory_used_bytes"] == 1024


def test_data_quality_sampling_gap_detection():
    engine = DataQualityEngine()
    t1 = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 13, 10, 0, 5, tzinfo=timezone.utc)
    t3 = datetime(2026, 11, 13, 12, 0, 0, tzinfo=timezone.utc)  # 2 hour gap

    df = pd.DataFrame([
        {"resource_id": "r1", "timestamp_utc": t1, "cpu_utilization_percent": 20.0},
        {"resource_id": "r1", "timestamp_utc": t2, "cpu_utilization_percent": 25.0},
        {"resource_id": "r1", "timestamp_utc": t3, "cpu_utilization_percent": 30.0},
    ])

    report = engine.audit(df)
    assert report.sampling_gaps_count >= 1
    assert any(i["category"] == "SAMPLING_GAPS" for i in report.issues)
