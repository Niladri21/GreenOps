"""Unit tests for GreenOps TelemetryMLPreprocessor time-series engine.

Validates multi-server grouping, future data leakage prevention, timestamp
normalization, missing-value preservation, and CSV compatibility.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from monitoring.engine.preprocessor import TelemetryMLPreprocessor
from monitoring.exporters.csv_exporter import CSVExporter


@pytest.fixture
def multi_server_df() -> pd.DataFrame:
    """Fixture providing multi-server telemetry records to test host isolation."""
    records = [
        # Server 1 - Sequence of 3 minutes
        {
            "server_id": "srv-01",
            "timestamp_utc": "2026-11-08T08:00:00Z",
            "cpu_usage_percent": 10.0,
            "memory_usage_percent": 50.0,
            "network_tx_throughput_bps": 1000.0,
            "network_rx_throughput_bps": 2000.0,
        },
        {
            "server_id": "srv-01",
            "timestamp_utc": "2026-11-08T08:01:00Z",
            "cpu_usage_percent": 20.0,
            "memory_usage_percent": 52.0,
            "network_tx_throughput_bps": 1200.0,
            "network_rx_throughput_bps": 2200.0,
        },
        {
            "server_id": "srv-01",
            "timestamp_utc": "2026-11-08T08:02:00Z",
            "cpu_usage_percent": 30.0,
            "memory_usage_percent": 54.0,
            "network_tx_throughput_bps": 1400.0,
            "network_rx_throughput_bps": 2400.0,
        },
        # Server 2 - Sequence of 2 minutes (unrelated machine)
        {
            "server_id": "srv-02",
            "timestamp_utc": "2026-11-08T08:00:00Z",
            "cpu_usage_percent": 80.0,
            "memory_usage_percent": 90.0,
            "network_tx_throughput_bps": 5000.0,
            "network_rx_throughput_bps": 8000.0,
        },
        {
            "server_id": "srv-02",
            "timestamp_utc": "2026-11-08T08:01:00Z",
            "cpu_usage_percent": 90.0,
            "memory_usage_percent": 92.0,
            "network_tx_throughput_bps": 5500.0,
            "network_rx_throughput_bps": 8500.0,
        },
    ]
    return pd.DataFrame(records)


class TestTelemetryMLPreprocessor:
    """Test suite for TelemetryMLPreprocessor data hygiene and feature generation."""

    def test_multi_server_grouping_prevents_cross_server_leakage(
        self, multi_server_df: pd.DataFrame
    ) -> None:
        """Verify lag features for server B do NOT leak observations from server A."""
        preprocessor = TelemetryMLPreprocessor(df=multi_server_df)
        featured = preprocessor.engineer_features()

        # Isolate rows for srv-02
        srv2_rows = featured[featured["server_id"] == "srv-02"].reset_index(drop=True)

        # Invariant: First observation of srv-02 MUST have NaN lag_1 (NOT 30.0 from srv-01!)
        assert np.isnan(srv2_rows.iloc[0]["cpu_util_lag_1"])
        assert srv2_rows.iloc[1]["cpu_util_lag_1"] == 80.0

        # Invariant: Rolling 5m average for srv-02 row 0 must be 80.0 (NOT combined with srv-01)
        assert srv2_rows.iloc[0]["cpu_util_roll_5m"] == 80.0

    def test_prevention_of_future_data_leakage(self, multi_server_df: pd.DataFrame) -> None:
        """Verify rolling calculations look backward only (center=False)."""
        preprocessor = TelemetryMLPreprocessor(df=multi_server_df)
        featured = preprocessor.engineer_features(rolling_windows=[2])

        srv1_rows = featured[featured["server_id"] == "srv-01"].reset_index(drop=True)

        # Row 0: cpu_usage=10.0 -> roll_2m=10.0
        # Row 1: cpu_usage=20.0 -> roll_2m=(10.0+20.0)/2 = 15.0
        # If it were centered or future-leaking, row 0 would include row 1!
        assert srv1_rows.iloc[0]["cpu_util_roll_2m"] == 10.0
        assert srv1_rows.iloc[1]["cpu_util_roll_2m"] == 15.0

    def test_configurable_rolling_windows_and_lags(self, multi_server_df: pd.DataFrame) -> None:
        """Verify preprocessor dynamically calculates requested windows and lags."""
        preprocessor = TelemetryMLPreprocessor(df=multi_server_df)
        featured = preprocessor.engineer_features(
            rolling_windows=[3, 10],
            lags=[1, 3],
        )

        assert "cpu_util_roll_3m" in featured.columns
        assert "cpu_util_roll_10m" in featured.columns
        assert "cpu_util_lag_1" in featured.columns
        assert "cpu_util_lag_3" in featured.columns

    def test_missing_values_preserved_as_nan_never_fabricated(self) -> None:
        """Verify None, empty strings, and NaN are never converted to zero."""
        records = [
            {
                "server_id": "srv-01",
                "timestamp_utc": "2026-11-08T08:00:00Z",
                "cpu_usage_percent": np.nan,  # Missing sensor
                "memory_swap_percent": None,  # No swap configured
                "network_tx_throughput_bps": 100.0,
                "network_rx_throughput_bps": 200.0,
            }
        ]
        preprocessor = TelemetryMLPreprocessor(df=pd.DataFrame(records))
        cleaned = preprocessor.clean_and_normalize()

        # Invariant: NaN and None must remain NaN, NOT converted to 0.0
        assert np.isnan(cleaned.iloc[0]["cpu_usage_percent"])
        assert np.isnan(cleaned.iloc[0]["memory_swap_percent"])

    def test_invalid_measurement_range_filtering(self) -> None:
        """Verify values outside physically possible bounds are masked as NaN."""
        records = [
            {
                "server_id": "srv-01",
                "timestamp_utc": "2026-11-08T08:00:00Z",
                "cpu_usage_percent": 105.0,  # Invalid: > 100%
                "memory_usage_percent": -5.0,  # Invalid: < 0%
                "network_tx_throughput_bps": -100.0,  # Invalid: negative
                "network_rx_throughput_bps": 500.0,
            }
        ]
        preprocessor = TelemetryMLPreprocessor(df=pd.DataFrame(records))
        cleaned = preprocessor.clean_and_normalize()

        assert np.isnan(cleaned.iloc[0]["cpu_usage_percent"])
        assert np.isnan(cleaned.iloc[0]["memory_usage_percent"])
        assert np.isnan(cleaned.iloc[0]["network_tx_throughput_bps"])
        assert cleaned.iloc[0]["network_rx_throughput_bps"] == 500.0

    def test_from_csv_integration_with_canonical_schema(self) -> None:
        """Verify from_csv constructor parses real CSV files with canonical headers."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_path = Path(tmp_dir) / "test_historical.csv"

            # Create mock CSV with canonical headers
            headers = list(CSVExporter.CANONICAL_FIELDNAMES)
            row = {h: "" for h in headers}
            row["server_id"] = "srv-csv"
            row["timestamp_utc"] = "2026-11-08T08:00:00+00:00"
            row["cpu_usage_percent"] = 45.0
            row["memory_usage_percent"] = 65.0
            row["network_tx_throughput_bps"] = 1500.0
            row["network_rx_throughput_bps"] = 2500.0

            df = pd.DataFrame([row])
            df.to_csv(csv_path, index=False)

            # Test from_csv constructor
            preprocessor = TelemetryMLPreprocessor.from_csv(csv_path)
            assert len(preprocessor.df) == 1

            featured = preprocessor.engineer_features()
            assert featured.iloc[0]["server_id"] == "srv-csv"
            assert featured.iloc[0]["cpu_util_roll_5m"] == 45.0
            # Empty fields must be parsed as NaN, not empty strings or 0
            assert np.isnan(featured.iloc[0]["memory_swap_percent"])

    def test_from_telemetry_batch_in_memory_ingestion(self) -> None:
        """Verify preprocessor ingests in-memory telemetry batches directly without CSV."""
        from datetime import datetime, timezone
        from monitoring.formatters.telemetry import (
            CommonTelemetryPayload,
            CPUStats,
            DiskStats,
            MemoryStats,
            MetricQuality,
            MetricQualityStatus,
            NetworkStats,
            SystemTelemetryPayload,
        )

        now = datetime.now(timezone.utc)
        payload1 = SystemTelemetryPayload(
            server_id="node-batch-01",
            timestamp_utc=now,
            cpu=CPUStats(usage_percent=25.0),
            memory=MemoryStats(total_bytes=1000, used_bytes=500, available_bytes=500, usage_percent=50.0),
            disk=DiskStats(total_bytes=1000, used_bytes=500, free_bytes=500, usage_percent=50.0),
            network=NetworkStats(bytes_sent=100, bytes_recv=200),
        )
        payload2 = CommonTelemetryPayload(
            resource_id="node-batch-02",
            timestamp=now,
            metrics={"cpu_utilization_percent": 75.0, "memory_utilization_percent": 80.0},
            quality={"cpu_utilization_percent": MetricQuality(status=MetricQualityStatus.VALID)},
        )

        preprocessor = TelemetryMLPreprocessor.from_telemetry_batch([payload1, payload2])
        assert len(preprocessor.df) == 2

        featured = preprocessor.engineer_features()
        assert len(featured) == 2
        assert "server_id" in featured.columns or "resource_id" in featured.columns

    def test_rolling_min_max_calculations(self, multi_server_df: pd.DataFrame) -> None:
        """Verify rolling min and max calculations are computed past-only."""
        preprocessor = TelemetryMLPreprocessor(df=multi_server_df)
        featured = preprocessor.engineer_features(rolling_windows=[2], include_min_max=True)

        srv1 = featured[featured["server_id"] == "srv-01"].reset_index(drop=True)
        # srv-01: row 0 cpu=10.0, row 1 cpu=20.0
        assert "cpu_util_min_2m" in srv1.columns
        assert "cpu_util_max_2m" in srv1.columns
        assert srv1.iloc[1]["cpu_util_min_2m"] == 10.0
        assert srv1.iloc[1]["cpu_util_max_2m"] == 20.0

    def test_impute_missing_forward_fill_bounded(self) -> None:
        """Verify forward-fill imputation respects max_stale_steps per server."""
        records = [
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:00:00Z", "cpu_usage_percent": 50.0},
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:01:00Z", "cpu_usage_percent": np.nan},
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:02:00Z", "cpu_usage_percent": np.nan},
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:03:00Z", "cpu_usage_percent": np.nan},  # 3rd consecutive
        ]
        preprocessor = TelemetryMLPreprocessor(df=pd.DataFrame(records))
        imputed = preprocessor.impute_missing(strategy="forward_fill", max_stale_steps=2)

        # Row 1 and 2 should be forward-filled (step 1 and 2)
        assert imputed.iloc[1]["cpu_usage_percent"] == 50.0
        assert imputed.iloc[2]["cpu_usage_percent"] == 50.0
        # Row 3 (3rd step) must remain NaN because max_stale_steps=2
        assert np.isnan(imputed.iloc[3]["cpu_usage_percent"])

    def test_impute_missing_mask_strategy(self) -> None:
        """Verify mask strategy generates boolean indicator columns."""
        records = [
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:00:00Z", "cpu_usage_percent": 50.0},
            {"server_id": "srv-01", "timestamp_utc": "2026-11-08T08:01:00Z", "cpu_usage_percent": np.nan},
        ]
        preprocessor = TelemetryMLPreprocessor(df=pd.DataFrame(records))
        imputed = preprocessor.impute_missing(strategy="mask")

        assert "cpu_usage_percent_is_missing" in imputed.columns
        assert imputed.iloc[0]["cpu_usage_percent_is_missing"] == 0
        assert imputed.iloc[1]["cpu_usage_percent_is_missing"] == 1

