"""
Tests for Feature Engineering in GreenOps ML Module.
Verifies time features, lag extraction, trailing rolling statistics,
experiment/run boundary protection, and zero future data leakage.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from ml.features.time_series_features import TimeSeriesFeatureGenerator


@pytest.fixture
def feature_generator():
    return TimeSeriesFeatureGenerator(
        lags=[1, 2, 3],
        rolling_windows=[2, 4],
        time_features=True,
        max_gap_multiplier=3.0,
    )


class TestTimeSeriesFeatures:
    """Test suite for feature generation and leakage safety."""

    def test_calendar_and_cyclical_time_features(self, feature_generator):
        df = pd.DataFrame({
            "timestamp": [
                "2026-04-01 00:00:00",
                "2026-04-01 06:00:00",
                "2026-04-01 12:00:00",
                "2026-04-01 18:00:00",
            ],
            "metric": [10.0, 20.0, 30.0, 40.0]
        })
        res = feature_generator.add_time_features(df)
        assert "hour" in res.columns
        assert "hour_sin" in res.columns
        assert "hour_cos" in res.columns
        assert "day_of_week" in res.columns
        assert "is_weekend" in res.columns

        # Verify math: at hour 0, sin(0) = 0, cos(0) = 1
        assert abs(res["hour_sin"].iloc[0] - 0.0) < 1e-4
        assert abs(res["hour_cos"].iloc[0] - 1.0) < 1e-4
        # At hour 6, sin(pi/2) = 1, cos(pi/2) = 0
        assert abs(res["hour_sin"].iloc[1] - 1.0) < 1e-4
        assert abs(res["hour_cos"].iloc[1] - 0.0) < 1e-4

    def test_lag_features_no_future_leakage(self, feature_generator):
        df = pd.DataFrame({
            "timestamp": [f"2026-04-01 10:0{i}:00" for i in range(5)],
            "cpu": [10.0, 20.0, 30.0, 40.0, 50.0]
        })
        res = feature_generator.add_lag_features(df, target_cols=["cpu"])
        assert "cpu_lag_1" in res.columns
        assert "cpu_lag_2" in res.columns

        # Row 0 cannot have lag_1 or lag_2 (must be NaN, strictly no future data)
        assert pd.isna(res["cpu_lag_1"].iloc[0])
        assert pd.isna(res["cpu_lag_2"].iloc[0])
        # Row 1 lag_1 must be row 0 value
        assert res["cpu_lag_1"].iloc[1] == 10.0
        # Row 2 lag_2 must be row 0 value
        assert res["cpu_lag_2"].iloc[2] == 10.0

    def test_rolling_features_strictly_trailing(self, feature_generator):
        df = pd.DataFrame({
            "timestamp": [f"2026-04-01 10:0{i}:00" for i in range(5)],
            "cpu": [10.0, 20.0, 30.0, 40.0, 50.0]
        })
        res = feature_generator.add_rolling_features(df, target_cols=["cpu"])
        assert "cpu_roll_mean_2" in res.columns

        # Window 2: row 0 mean = 10.0 (min_periods=1)
        assert res["cpu_roll_mean_2"].iloc[0] == 10.0
        # Window 2: row 1 mean = (10 + 20) / 2 = 15.0
        assert res["cpu_roll_mean_2"].iloc[1] == 15.0
        # Window 2: row 2 mean = (20 + 30) / 2 = 25.0
        assert res["cpu_roll_mean_2"].iloc[2] == 25.0

    def test_group_boundary_protection(self, feature_generator):
        """Verify lags and rolling DO NOT spill across distinct nodes or workers."""
        df = pd.DataFrame({
            "node_id": ["N1", "N1", "N1", "N2", "N2", "N2"],
            "timestamp": [
                "2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00",
                "2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00"
            ],
            "cpu": [100.0, 110.0, 120.0, 1.0, 2.0, 3.0]
        })
        res = feature_generator.add_lag_features(df, target_cols=["cpu"], group_cols=["node_id"])
        
        # Row 3 is the first row for N2. Its lag_1 MUST BE NaN, NOT 120.0 from N1!
        n2_row0 = res[res["node_id"] == "N2"].iloc[0]
        assert pd.isna(n2_row0["cpu_lag_1"]), "CRITICAL BUG: Leakage across node boundaries!"
        
        n2_row1 = res[res["node_id"] == "N2"].iloc[1]
        assert n2_row1["cpu_lag_1"] == 1.0, "Expected lag_1 within N2 group"

    def test_timestamp_gap_isolation(self, feature_generator):
        """Verify lags DO NOT span across large gaps (e.g. server maintenance)."""
        df = pd.DataFrame({
            "timestamp": [
                "2026-04-01 10:00:00",
                "2026-04-01 10:01:00",
                "2026-04-05 10:00:00",  # 4-day gap!
                "2026-04-05 10:01:00"
            ],
            "cpu": [10.0, 20.0, 80.0, 90.0]
        })
        # 60s sampling, gap threshold 180s
        res = feature_generator.add_lag_features(df, target_cols=["cpu"], max_gap_seconds=180.0)
        
        # Row 2 is right after the 4-day gap. Its lag_1 MUST BE NaN!
        assert pd.isna(res["cpu_lag_1"].iloc[2]), "CRITICAL BUG: Lag leaked across large timestamp gap!"
        # Row 3 is 1 minute after Row 2 (within same segment) -> lag_1 is 80.0
        assert res["cpu_lag_1"].iloc[3] == 80.0

