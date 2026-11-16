"""End-to-End integration tests for GreenOps Telemetry Pipeline."""

from datetime import datetime, timedelta, timezone
import pytest

from monitoring.agent.agent import MonitoringAgent
from telemetry_pipeline.config.pipeline_config import PipelineConfig
from telemetry_pipeline.pipeline import TelemetryPipeline


def test_pipeline_e2e_batch_execution():
    pipeline = TelemetryPipeline()
    base = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)

    # Generate 60 synthetic telemetry snapshots across 2 servers
    raw_batch = []
    for srv_id in ["srv-web-01", "srv-db-01"]:
        for i in range(30):
            raw_batch.append({
                "agent_id": srv_id,
                "timestamp": (base + timedelta(seconds=i * 5)).isoformat(),
                "agent_version": "1.0.0",
                "system": {"operating_system": "linux", "hostname": srv_id},
                "cpu": {"utilization_percent": 20.0 + (i % 15), "physical_cores": 4, "logical_cores": 8},
                "memory": {"total_bytes": 8589934592, "used_bytes": 4294967296, "utilization_percent": 50.0},
                "disk": {"total_bytes": 107374182400, "used_bytes": 53687091200, "utilization_percent": 50.0},
                "network": {"rx_throughput_bps": 100000.0, "tx_throughput_bps": 50000.0},
            })

    result = pipeline.run(raw_batch, target_column="cpu_utilization_percent", forecast_horizon_steps=1)

    assert result.ingestion.valid_count == 60
    assert result.ingestion.rejected_count == 0
    assert result.quality_report.total_records == 60
    assert result.train_dataset.sample_count > 0
    assert result.val_dataset.sample_count > 0
    assert result.test_dataset.sample_count > 0
    assert result.train_dataset.feature_count > 5
    assert result.fitted_scaler is not None


def test_pipeline_live_monitoring_agent_integration():
    """Verify integration by taking real live metrics from MonitoringAgent and feeding pipeline."""
    agent = MonitoringAgent()
    payload = agent.collect_once()
    assert payload is not None

    # Payload has to_normalized_agent_dict()
    agent_dict = payload.to_normalized_agent_dict()

    pipeline = TelemetryPipeline()
    ingest_res = pipeline.ingestor.ingest_single(agent_dict)
    assert ingest_res.valid_count == 1
    assert ingest_res.rejected_count == 0

    norm_df = pipeline.normalizer.normalize_batch(ingest_res.valid_records)
    assert len(norm_df) == 1
    assert "cpu_utilization_percent" in norm_df.columns
    assert "memory_utilization_percent" in norm_df.columns
    assert "resource_id" in norm_df.columns


def test_pipeline_inference_mode():
    pipeline = TelemetryPipeline()
    base = datetime(2026, 11, 13, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Train on baseline batch
    train_batch = [
        {
            "resource_id": "srv-inf-01",
            "timestamp_utc": (base + timedelta(seconds=i * 5)).isoformat(),
            "cpu_utilization_percent": 25.0 + i,
            "memory_utilization_percent": 40.0,
        }
        for i in range(20)
    ]
    train_res = pipeline.run(train_batch)
    fitted_scaler = train_res.fitted_scaler
    feature_cols = train_res.train_dataset.feature_names

    # 2. Live incoming sample
    live_sample = [{
        "agent_id": "srv-inf-01",
        "timestamp": (base + timedelta(seconds=120)).isoformat(),
        "cpu": {"utilization_percent": 45.0},
        "memory": {"utilization_percent": 42.0},
    }]

    inf_ds = pipeline.prepare_for_inference(live_sample, fitted_scaler, feature_cols)
    assert inf_ds.sample_count == 1
    assert set(inf_ds.feature_names) == set(feature_cols)
