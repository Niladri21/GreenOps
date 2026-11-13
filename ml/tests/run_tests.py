"""
Test runner for GreenOps ML Module using standard library unittest.
Allows running the full test suite with zero extra dependencies.
"""

import sys
import os
import unittest

# Ensure repo root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

import pandas as pd
import numpy as np
from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.data.adapters.codef_adapter import CODEFAdapter
from ml.features.time_series_features import TimeSeriesFeatureGenerator


class TestAIClusterKPIAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = AIClusterKPIAdapter()

    def test_file_discovery(self):
        files = self.adapter.discover_files()
        self.assertEqual(len(files), 4)
        basenames = [os.path.basename(f) for f in files]
        for expected in ["groundtruth.csv", "test.csv", "train1.csv", "train2.csv"]:
            self.assertIn(expected, basenames)

    def test_inspection_structure(self):
        report = self.adapter.inspect()
        self.assertEqual(report["dataset_name"], "AIClusterKPI")
        self.assertEqual(report["files_discovered"], 4)
        self.assertIn("test.csv", report["files"])
        self.assertEqual(report["files"]["test.csv"]["sampling_interval_sec"], 60.0)
        self.assertEqual(report["files"]["test.csv"]["missing_values"], 0)
        self.assertEqual(report["files"]["test.csv"]["duplicate_timestamps"], 0)

    def test_negative_cpu_clamping(self):
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00"],
            "cpu-N1": [10.5, -5.2, 20.0],
            "cpu-N2": [-674.64, 4.4, -0.01],
            "mem_gb-N1": [200.0, 200.0, 200.0],
            "mem_gb-N2": [190.0, 190.0, 190.0],
            "disk_io-N1": [0.1, 0.1, 0.1],
            "disk_io-N2": [0.1, 0.1, 0.1],
            "net_in-N1": [2.0, 2.0, 2.0],
            "net_in-N2": [1.5, 1.5, 1.5],
        })
        cleaned, stats = self.adapter.clean_telemetry(df_dummy)
        self.assertTrue((cleaned["cpu-N1"] >= 0.0).all())
        self.assertTrue((cleaned["cpu-N2"] >= 0.0).all())
        self.assertEqual(stats["negative_cpu_clamped"], 3)
        self.assertEqual(cleaned["cpu-N1"].iloc[1], 0.0)
        self.assertEqual(cleaned["cpu-N2"].iloc[0], 0.0)

    def test_net_in_unit_normalization(self):
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00", "2026-04-01 10:01:00"],
            "cpu-N1": [5.0, 5.0],
            "mem_gb-N1": [200.0, 200.0],
            "disk_io-N1": [0.1, 0.1],
            "net_in-N1": [2.5, 2500000.0],
        })
        cleaned, stats = self.adapter.clean_telemetry(df_dummy)
        self.assertEqual(stats["net_in_scaled_from_bytes"], 1)
        self.assertAlmostEqual(cleaned["net_in-N1"].iloc[1], 2.5, places=4)

    def test_node_level_melting(self):
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00"],
            "cpu-N1": [10.0], "cpu-N2": [20.0], "cpu-N3": [30.0],
            "cpu-N4": [40.0], "cpu-N6": [60.0], "cpu-N7": [70.0], "cpu-N8": [80.0],
            "mem_gb-N1": [100.0], "mem_gb-N2": [100.0], "mem_gb-N3": [100.0],
            "mem_gb-N4": [100.0], "mem_gb-N6": [100.0], "mem_gb-N7": [100.0], "mem_gb-N8": [100.0],
            "disk_io-N1": [0.1], "disk_io-N2": [0.1], "disk_io-N3": [0.1],
            "disk_io-N4": [0.1], "disk_io-N6": [0.1], "disk_io-N7": [0.1], "disk_io-N8": [0.1],
            "net_in-N1": [1.0], "net_in-N2": [1.0], "net_in-N3": [1.0],
            "net_in-N4": [1.0], "net_in-N6": [1.0], "net_in-N7": [1.0], "net_in-N8": [1.0],
            "cluster_pending_cluster": [5.0],
            "cluster_api_latency_cluster": [20.0],
            "cluster_restarts_cluster": [0.0]
        })
        melted = self.adapter.melt_to_node_level(df_dummy)
        self.assertEqual(len(melted), 7)
        self.assertEqual(set(melted["node_id"]), set(self.adapter.NODES))
        self.assertIn("cpu_utilization_pct", melted.columns)
        self.assertIn("mem_available_gb", melted.columns)


class TestCODEFAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = CODEFAdapter()

    def test_nested_file_discovery(self):
        all_disc = self.adapter.discover_all()
        self.assertEqual(len(all_disc["csv"]), 360)
        self.assertEqual(len(all_disc["txt"]), 2)
        self.assertEqual(len(all_disc["md"]), 1)
        self.assertEqual(len(self.adapter.discover_files()), 360)

    def test_cpu_percentage_parsing(self):
        self.assertEqual(CODEFAdapter.parse_cpu_percentage("22.9%"), 22.9)
        self.assertEqual(CODEFAdapter.parse_cpu_percentage("0.0%"), 0.0)
        self.assertEqual(CODEFAdapter.parse_cpu_percentage("100%"), 100.0)
        self.assertEqual(CODEFAdapter.parse_cpu_percentage(" 1.68 % "), 1.68)
        self.assertIsNone(CODEFAdapter.parse_cpu_percentage(None))

    def test_ram_unit_parsing(self):
        self.assertAlmostEqual(CODEFAdapter.parse_ram_to_gib("1.04 GiB"), 1.04, places=4)
        self.assertAlmostEqual(CODEFAdapter.parse_ram_to_gib("1024 MiB"), 1.0, places=4)
        self.assertAlmostEqual(CODEFAdapter.parse_ram_to_gib("512 MiB"), 0.5, places=4)
        self.assertAlmostEqual(CODEFAdapter.parse_ram_to_gib(f"{1024**3} B"), 1.0, places=4)

    def test_sampling_interval_detection(self):
        report = self.adapter.inspect()
        self.assertIn(30.0, report["experiments"]["Experiment_1"]["observed_sampling_intervals_sec"])
        self.assertIn(5.0, report["experiments"]["Experiment_2"]["observed_sampling_intervals_sec"])
        self.assertIn(5.0, report["experiments"]["Experiment_3"]["observed_sampling_intervals_sec"])

    def test_experiment_loading_and_cleaning(self):
        exp1 = self.adapter.load_experiment_1()
        self.assertGreater(len(exp1), 0)
        self.assertIn("cpu_utilization_pct", exp1.columns)
        self.assertIn("is_idle", exp1.columns)
        self.assertIn("sampling_interval_sec", exp1.columns)

        exp2 = self.adapter.load_experiment_2()
        self.assertGreater(len(exp2), 0)
        self.assertIn("workload_type", exp2.columns)
        self.assertTrue((exp2["workload_type"] == "two_stage_mixed").all())
        self.assertTrue((exp2["sampling_interval_sec"] == 5.0).all())


class TestTimeSeriesFeatures(unittest.TestCase):
    def setUp(self):
        self.gen = TimeSeriesFeatureGenerator(
            lags=[1, 2, 3],
            rolling_windows=[2, 4],
            time_features=True,
            max_gap_multiplier=3.0,
        )

    def test_calendar_and_cyclical_time_features(self):
        df = pd.DataFrame({
            "timestamp": [
                "2026-04-01 00:00:00",
                "2026-04-01 06:00:00",
                "2026-04-01 12:00:00",
                "2026-04-01 18:00:00",
            ],
            "metric": [10.0, 20.0, 30.0, 40.0]
        })
        res = self.gen.add_time_features(df)
        self.assertIn("hour", res.columns)
        self.assertIn("hour_sin", res.columns)
        self.assertIn("hour_cos", res.columns)
        self.assertIn("day_of_week", res.columns)
        self.assertIn("is_weekend", res.columns)
        self.assertAlmostEqual(res["hour_sin"].iloc[0], 0.0, places=4)
        self.assertAlmostEqual(res["hour_cos"].iloc[0], 1.0, places=4)
        self.assertAlmostEqual(res["hour_sin"].iloc[1], 1.0, places=4)
        self.assertAlmostEqual(res["hour_cos"].iloc[1], 0.0, places=4)

    def test_lag_features_no_future_leakage(self):
        df = pd.DataFrame({
            "timestamp": [f"2026-04-01 10:0{i}:00" for i in range(5)],
            "cpu": [10.0, 20.0, 30.0, 40.0, 50.0]
        })
        res = self.gen.add_lag_features(df, target_cols=["cpu"])
        self.assertIn("cpu_lag_1", res.columns)
        self.assertIn("cpu_lag_2", res.columns)
        self.assertTrue(pd.isna(res["cpu_lag_1"].iloc[0]))
        self.assertTrue(pd.isna(res["cpu_lag_2"].iloc[0]))
        self.assertEqual(res["cpu_lag_1"].iloc[1], 10.0)
        self.assertEqual(res["cpu_lag_2"].iloc[2], 10.0)

    def test_rolling_features_strictly_trailing(self):
        df = pd.DataFrame({
            "timestamp": [f"2026-04-01 10:0{i}:00" for i in range(5)],
            "cpu": [10.0, 20.0, 30.0, 40.0, 50.0]
        })
        res = self.gen.add_rolling_features(df, target_cols=["cpu"])
        self.assertIn("cpu_roll_mean_2", res.columns)
        self.assertEqual(res["cpu_roll_mean_2"].iloc[0], 10.0)
        self.assertEqual(res["cpu_roll_mean_2"].iloc[1], 15.0)
        self.assertEqual(res["cpu_roll_mean_2"].iloc[2], 25.0)

    def test_group_boundary_protection(self):
        df = pd.DataFrame({
            "node_id": ["N1", "N1", "N1", "N2", "N2", "N2"],
            "timestamp": [
                "2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00",
                "2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00"
            ],
            "cpu": [100.0, 110.0, 120.0, 1.0, 2.0, 3.0]
        })
        res = self.gen.add_lag_features(df, target_cols=["cpu"], group_cols=["node_id"])
        n2_row0 = res[res["node_id"] == "N2"].iloc[0]
        self.assertTrue(pd.isna(n2_row0["cpu_lag_1"]), "Data leakage across node boundaries!")
        n2_row1 = res[res["node_id"] == "N2"].iloc[1]
        self.assertEqual(n2_row1["cpu_lag_1"], 1.0)

    def test_timestamp_gap_isolation(self):
        df = pd.DataFrame({
            "timestamp": [
                "2026-04-01 10:00:00",
                "2026-04-01 10:01:00",
                "2026-04-05 10:00:00",
                "2026-04-05 10:01:00"
            ],
            "cpu": [10.0, 20.0, 80.0, 90.0]
        })
        res = self.gen.add_lag_features(df, target_cols=["cpu"], max_gap_seconds=180.0)
        self.assertTrue(pd.isna(res["cpu_lag_1"].iloc[2]), "Lag leaked across large gap!")
        self.assertEqual(res["cpu_lag_1"].iloc[3], 80.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

