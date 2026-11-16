"""Unit and integration tests for Phase 2 Isolation Forest anomaly detection.

Covers:
1. Normal observations
2. Anomalous observations
3. Benign events (ground-truth label mapping + baseline stability)
4. Missing features
5. Invalid input (NaNs, negative values, CPU > 100%, invalid timestamps, empty input)
6. Timestamp ordering invariance and input row order preservation
7. Saved Joblib model loading and prediction schema compliance
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.features.anomaly_features import AnomalyFeatureBuilder
from ml.inference.anomaly_predictor import AnomalyPredictor, predict_anomalies
from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector
from ml.schemas.anomaly import AnomalyPrediction


def _make_baseline_series(
    n_rows: int = 300,
    node_id: str = "N1",
    start: str = "2026-04-01 00:00:00",
    seed: int = 42,
) -> pd.DataFrame:
    """Create a synthetic normal cluster node telemetry series at 60s intervals."""
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range(start=start, periods=n_rows, freq="60s")
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "node_id": [node_id] * n_rows,
            "cpu_utilization_pct": np.clip(25.0 + rng.normal(0.0, 1.5, n_rows), 0.0, 100.0),
            "mem_available_gb": np.maximum(180.0 + rng.normal(0.0, 0.25, n_rows), 1.0),
            "disk_io_wait": np.maximum(0.5 + rng.normal(0.0, 0.08, n_rows), 0.0),
            "net_in_mbps": np.maximum(10.0 + rng.normal(0.0, 0.6, n_rows), 0.0),
        }
    )


class TestIsolationForestAnomalyDetection(unittest.TestCase):
    """Test suite for Phase 2 Isolation Forest anomaly detection pipeline."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="greenops_if_test_"))
        train_df = pd.concat(
            [
                _make_baseline_series(n_rows=360, node_id="N1", seed=11),
                _make_baseline_series(n_rows=360, node_id="N2", seed=22),
            ],
            ignore_index=True,
        )
        cls.detector = IsolationForestDetector(
            n_estimators=100,
            max_samples=128,
            contamination=0.02,
            random_state=42,
        )
        cls.detector.fit(train_df, training_datasets=["synthetic_train"])
        saved = cls.detector.save(artifact_dir=str(cls.tmp_dir))
        cls.model_path = Path(saved["model_path"])
        cls.metadata_path = Path(saved["metadata_path"])

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_normal_observations(self) -> None:
        """Steady normal telemetry window should predominantly be flagged normal (0)."""
        normal_df = _make_baseline_series(
            n_rows=80, node_id="N1", start="2026-04-02 00:00:00", seed=101
        )
        preds = self.detector.predict_df(normal_df)

        self.assertEqual(len(preds), len(normal_df))
        self.assertEqual(set(preds["anomaly_flag"].unique()).issubset({0, 1}), True)
        # Normal steady series should have very few or zero flags (<= 10%)
        self.assertLessEqual(float(preds["anomaly_flag"].mean()), 0.10)
        # Most normal samples should have anomaly_score < threshold (0.0)
        self.assertLess(float(preds["anomaly_score"].median()), 0.0)
        self.assertIn("normal", set(preds["severity"].unique()))

    def test_anomalous_observations(self) -> None:
        """Gradual memory leak + severe I/O / CPU anomaly must be flagged with severity."""
        df = _make_baseline_series(
            n_rows=90, node_id="N1", start="2026-04-02 06:00:00", seed=202
        )
        # Inject anomalous regime in final 20 minutes: progressive leak + disk/CPU stutter
        leak_steps = np.arange(1, 21, dtype=np.float64)
        df.loc[70:89, "mem_available_gb"] = df.loc[70:89, "mem_available_gb"] - (leak_steps * 0.4)
        df.loc[70:89, "disk_io_wait"] = 8.5 + (leak_steps * 0.25)
        df.loc[70:89, "cpu_utilization_pct"] = 92.0

        preds = self.detector.predict_df(df)
        anomalous_tail = preds.iloc[75:]

        self.assertGreaterEqual(int(anomalous_tail["anomaly_flag"].sum()), 10)
        self.assertGreater(float(anomalous_tail["anomaly_score"].mean()), 0.0)
        self.assertTrue(
            any(sev in {"low", "medium", "high", "critical"} for sev in anomalous_tail["severity"])
        )

    def test_benign_events_and_groundtruth_alignment(self) -> None:
        """Benign events (Log_Rotation, Metric_Scraping) must have gt_is_anomaly=0 and stay baseline."""
        test_node = _make_baseline_series(
            n_rows=40, node_id="N1", start="2026-04-03 00:00:00", seed=303
        )
        # Subtle benign bump well within normal operational variation
        test_node.loc[10:14, "cpu_utilization_pct"] = 27.0
        test_node.loc[25:29, "net_in_mbps"] = 10.8

        gt = pd.DataFrame(
            [
                {
                    "start_time": "2026-04-03 00:10:00",
                    "end_time": "2026-04-03 00:14:00",
                    "event": "Log_Rotation",
                    "node": "N1",
                    "is_anomaly": 0,
                },
                {
                    "start_time": "2026-04-03 00:25:00",
                    "end_time": "2026-04-03 00:29:00",
                    "event": "Metric_Scraping",
                    "node": "N1",
                    "is_anomaly": 0,
                },
                {
                    "start_time": "2026-04-03 00:32:00",
                    "end_time": "2026-04-03 00:35:00",
                    "event": "CPU_Sync_Stutter",
                    "node": "N1",
                    "is_anomaly": 1,
                },
            ]
        )

        aligned = AIClusterKPIAdapter.align_groundtruth_node_level(test_node, gt)
        self.assertEqual(int(aligned.loc[10:14, "gt_is_anomaly"].sum()), 0)
        self.assertTrue((aligned.loc[10:14, "gt_event"] == "Log_Rotation").all())
        self.assertEqual(int(aligned.loc[25:29, "gt_is_anomaly"].sum()), 0)
        self.assertTrue((aligned.loc[25:29, "gt_event"] == "Metric_Scraping").all())
        self.assertEqual(int(aligned.loc[32:35, "gt_is_anomaly"].sum()), 4)
        self.assertTrue((aligned.loc[32:35, "gt_event"] == "CPU_Sync_Stutter").all())

        # Model predictions during benign routine windows should not flag all points as anomalies
        preds = self.detector.predict_df(test_node)
        self.assertEqual(int(preds.loc[10:14, "anomaly_flag"].sum()), 0)
        self.assertEqual(int(preds.loc[25:29, "anomaly_flag"].sum()), 0)

    def test_missing_features_raises_value_error(self) -> None:
        """Omitting any required input column must raise ValueError."""
        base_df = _make_baseline_series(n_rows=10)
        for missing_col in AnomalyFeatureBuilder.REQUIRED_INPUT_COLS:
            bad_df = base_df.drop(columns=[missing_col])
            with self.subTest(missing_col=missing_col):
                with self.assertRaises(ValueError):
                    self.detector.predict_df(bad_df)

    def test_invalid_inputs_raise_value_error(self) -> None:
        """Empty DF, NaN, negative KPI, CPU > 100%, empty node_id, bad timestamp must fail loudly."""
        base_df = _make_baseline_series(n_rows=10)

        # 1. Empty DataFrame
        with self.assertRaises(ValueError):
            self.detector.predict_df(base_df.iloc[0:0])

        # 2. NaN measurement
        nan_df = base_df.copy()
        nan_df.loc[3, "mem_available_gb"] = np.nan
        with self.assertRaises(ValueError):
            self.detector.predict_df(nan_df)

        # 3. Negative measurement
        neg_df = base_df.copy()
        neg_df.loc[2, "net_in_mbps"] = -1.5
        with self.assertRaises(ValueError):
            self.detector.predict_df(neg_df)

        # 4. CPU > 100%
        over_cpu_df = base_df.copy()
        over_cpu_df.loc[4, "cpu_utilization_pct"] = 105.0
        with self.assertRaises(ValueError):
            self.detector.predict_df(over_cpu_df)

        # 5. Invalid timestamp
        bad_ts_df = base_df.copy()
        bad_ts_df["timestamp"] = bad_ts_df["timestamp"].astype(str)
        bad_ts_df.loc[1, "timestamp"] = "not-a-timestamp"
        with self.assertRaises(ValueError):
            self.detector.predict_df(bad_ts_df)

        # 6. Empty node_id
        bad_node_df = base_df.copy()
        bad_node_df.loc[0, "node_id"] = "   "
        with self.assertRaises(ValueError):
            self.detector.predict_df(bad_node_df)

    def test_timestamp_ordering_invariance_and_row_preservation(self) -> None:
        """Shuffled timestamps must produce identical per-(timestamp, node_id) scores & flags."""
        sorted_df = _make_baseline_series(
            n_rows=60, node_id="N1", start="2026-04-04 00:00:00", seed=404
        )
        sorted_df.loc[45:50, "mem_available_gb"] -= np.arange(1, 7) * 0.5
        shuffled_df = sorted_df.sample(frac=1.0, random_state=99).reset_index(drop=True)

        pred_sorted = self.detector.predict_df(sorted_df, preserve_input_order=True)
        pred_shuffled = self.detector.predict_df(shuffled_df, preserve_input_order=True)

        # Input row order must match caller order when preserve_input_order=True
        pd.testing.assert_series_equal(
            pd.to_datetime(pred_shuffled["timestamp"]),
            pd.to_datetime(shuffled_df["timestamp"]),
            check_names=False,
        )

        # After aligning by (timestamp, node_id), scores and flags must match identically
        aligned_shuffled = (
            pred_shuffled.sort_values(["node_id", "timestamp"])
            .reset_index(drop=True)
        )
        np.testing.assert_allclose(
            pred_sorted["anomaly_score"].to_numpy(),
            aligned_shuffled["anomaly_score"].to_numpy(),
            atol=1e-6,
        )
        np.testing.assert_array_equal(
            pred_sorted["anomaly_flag"].to_numpy(),
            aligned_shuffled["anomaly_flag"].to_numpy(),
        )

    def test_model_loading_and_prediction_contract(self) -> None:
        """Joblib model loading and AnomalyPredictor output must satisfy AnomalyPrediction schema."""
        self.assertTrue(self.model_path.exists())
        self.assertTrue(self.metadata_path.exists())

        predictor = AnomalyPredictor(artifact_path=str(self.model_path))
        sample_df = _make_baseline_series(n_rows=15, node_id="N1", seed=505)
        records = predictor.predict(sample_df)

        self.assertEqual(len(records), 15)
        for rec in records:
            validated = AnomalyPrediction(**rec)
            self.assertEqual(validated.model_version, IsolationForestDetector.MODEL_VERSION)
            self.assertEqual(validated.node_id, "N1")

        # Functional helper and single-point inference
        func_records = predict_anomalies(sample_df.iloc[:3], artifact_path=str(self.model_path))
        self.assertEqual(len(func_records), 3)
        single = predictor.predict_single(
            timestamp="2026-04-05 12:00:00",
            node_id="N1",
            cpu_utilization_pct=25.0,
            mem_available_gb=180.0,
            disk_io_wait=0.5,
            net_in_mbps=10.0,
        )
        self.assertEqual(single["node_id"], "N1")
        self.assertIn("anomaly_score", single)
        self.assertIn("supporting_kpis", single)

    def test_production_artifact_load_if_present(self) -> None:
        """Verify saved production artifact in ml/artifacts/anomaly/ loads and scores cleanly."""
        prod_artifact = Path("ml/artifacts/anomaly/isolation_forest_pipeline.joblib")
        if not prod_artifact.exists():
            self.skipTest("Production artifact not yet generated.")

        predictor = AnomalyPredictor(artifact_path=str(prod_artifact))
        sample = _make_baseline_series(n_rows=10, node_id="N1", seed=777)
        records = predictor.predict(sample)
        self.assertEqual(len(records), 10)
        self.assertEqual(records[0]["model_version"], IsolationForestDetector.MODEL_VERSION)


if __name__ == "__main__":
    unittest.main(verbosity=2)
