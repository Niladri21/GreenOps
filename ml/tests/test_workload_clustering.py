"""Unit & Integration Tests for Phase 4 Workload Clustering (K-Means)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ml.inference.workload_predictor import WorkloadClusterPredictor
from ml.models.workload_classification.kmeans_clusterer import (
    WorkloadFeatureBuilder,
    WorkloadKMeansClusterer,
)
from ml.schemas.workload_classification import (
    WorkloadClusterPrediction,
    WorkloadClusteringMetadata,
)


def _make_synthetic_telemetry(
    n_steps: int = 80,
    interval_sec: int = 30,
    base_cpu: float = 20.0,
    base_ram: float = 1.2,
    seed: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range("2025-09-01T00:00:00", periods=n_steps, freq=f"{interval_sec}s")
    cpu = np.clip(base_cpu + np.sin(np.linspace(0, 6, n_steps)) * 4.0 + rng.normal(0, 0.5, n_steps), 0.1, 100.0)
    ram = np.clip(base_ram + rng.normal(0, 0.02, n_steps), 0.2, 64.0)
    return pd.DataFrame({
        "timestamp": ts,
        "cpu_utilization_pct": cpu,
        "mem_used_gib": ram,
    })


class TestWorkloadClustering(unittest.TestCase):
    def setUp(self) -> None:
        self.builder = WorkloadFeatureBuilder()
        df_low, _ = self.builder.transform_single_run(
            _make_synthetic_telemetry(60, base_cpu=12.0, base_ram=1.0, seed=1)
        )
        df_mid, _ = self.builder.transform_single_run(
            _make_synthetic_telemetry(60, base_cpu=45.0, base_ram=2.0, seed=2)
        )
        df_high, _ = self.builder.transform_single_run(
            _make_synthetic_telemetry(60, base_cpu=82.0, base_ram=3.2, seed=3)
        )
        self.train_feat = pd.concat([df_low, df_mid, df_high], ignore_index=True)

    def test_save_load_roundtrip_and_feature_order_invariance(self) -> None:
        model = WorkloadKMeansClusterer(n_clusters=3, n_init=10, random_state=42)
        model.fit(self.train_feat)
        orig_ids, orig_dists = model.predict(self.train_feat)

        with tempfile.TemporaryDirectory() as tmpdir:
            saved = model.save(artifact_dir=tmpdir)
            reloaded = WorkloadKMeansClusterer.load_from_artifacts(
                kmeans_path=saved["kmeans_model"],
                scaler_path=saved["scaler"],
                distance_threshold_p99=5.0,
                cluster_descriptions={0: "C0", 1: "C1", 2: "C2"},
            )

            # Shuffle columns and retain only required features in reverse order
            shuffled = self.train_feat[list(reversed(WorkloadFeatureBuilder.FEATURE_NAMES))].copy()
            new_ids, new_dists = reloaded.predict(shuffled)

            np.testing.assert_array_equal(orig_ids, new_ids)
            np.testing.assert_allclose(orig_dists, new_dists, atol=1e-5)

    def test_training_inference_scaling_consistency(self) -> None:
        model = WorkloadKMeansClusterer(n_clusters=3, n_init=10, random_state=42).fit(self.train_feat)
        scaled_api = model.transform_scaled(self.train_feat)

        raw_mat = self.train_feat[WorkloadFeatureBuilder.FEATURE_NAMES].to_numpy(dtype=np.float32)
        expected_scaled = (raw_mat - model.scaler.mean_) / model.scaler.scale_
        np.testing.assert_allclose(scaled_api, expected_scaled, rtol=1e-5, atol=1e-5)

        pred_ids, pred_dists = model.predict(self.train_feat)
        centers = model.model.cluster_centers_
        manual_dists = np.linalg.norm(expected_scaled[:, None, :] - centers[None, :, :], axis=2)
        manual_ids = np.argmin(manual_dists, axis=1)
        np.testing.assert_array_equal(pred_ids, manual_ids)
        np.testing.assert_allclose(pred_dists, manual_dists[np.arange(len(manual_ids)), manual_ids], atol=1e-5)

    def test_missing_invalid_or_insufficient_inputs(self) -> None:
        model = WorkloadKMeansClusterer(n_clusters=3, random_state=42).fit(self.train_feat)

        # Missing required feature
        bad_cols = self.train_feat.drop(columns=["cpu_trend_300s"])
        with self.assertRaises(ValueError):
            model.predict(bad_cols)

        # NaN value
        nan_df = self.train_feat.copy()
        nan_df.loc[0, "mem_used_gib"] = np.nan
        with self.assertRaises(ValueError):
            model.predict(nan_df)

        # Empty DataFrame
        with self.assertRaises(ValueError):
            model.predict(self.train_feat.iloc[:0])

        # Insufficient (< 300s) raw telemetry history for inference predictor
        with tempfile.TemporaryDirectory() as tmpdir:
            saved = model.save(artifact_dir=tmpdir)
            meta_path = os.path.join(tmpdir, "clustering_metadata.json")
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({"validation_p99_centroid_distance": 3.0, "cluster_profiles": {}}, f)

            predictor = WorkloadClusterPredictor(
                kmeans_path=saved["kmeans_model"],
                scaler_path=saved["scaler"],
                metadata_path=meta_path,
            )
            short_hist = _make_synthetic_telemetry(n_steps=6, interval_sec=30)  # 150s < 300s
            with self.assertRaises(ValueError):
                predictor.predict_latest(short_hist)

    def test_no_training_during_inference_and_causal_no_future_leakage(self) -> None:
        model = WorkloadKMeansClusterer(n_clusters=3, random_state=42).fit(self.train_feat)

        with tempfile.TemporaryDirectory() as tmpdir:
            saved = model.save(artifact_dir=tmpdir)
            meta_path = os.path.join(tmpdir, "clustering_metadata.json")
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "validation_p99_centroid_distance": 4.0,
                        "cluster_profiles": {
                            "0": {"descriptive_label": "Cluster 0"},
                            "1": {"descriptive_label": "Cluster 1"},
                            "2": {"descriptive_label": "Cluster 2"},
                        },
                    },
                    f,
                )

            predictor = WorkloadClusterPredictor(
                kmeans_path=saved["kmeans_model"],
                scaler_path=saved["scaler"],
                metadata_path=meta_path,
            )

            hist = _make_synthetic_telemetry(n_steps=40, interval_sec=30, base_cpu=30.0, base_ram=1.5, seed=9)
            hist_perturbed_future = hist.copy()
            hist_perturbed_future.loc[hist_perturbed_future.index[-5:], "cpu_utilization_pct"] = 99.0
            hist_perturbed_future.loc[hist_perturbed_future.index[-5:], "mem_used_gib"] = 12.0

            with patch("sklearn.cluster.KMeans.fit", side_effect=AssertionError("KMeans.fit called during inference")), \
                 patch("sklearn.preprocessing.StandardScaler.fit", side_effect=AssertionError("StandardScaler.fit called during inference")):
                preds_orig = predictor.predict_from_history(hist)
                preds_pert = predictor.predict_from_history(hist_perturbed_future)

            # Earlier rows before the perturbed tail must match identically (causal strictly <= t)
            cutoff = len(preds_orig) - 5
            self.assertGreater(cutoff, 0)
            for i in range(cutoff):
                self.assertEqual(preds_orig[i]["cluster_id"], preds_pert[i]["cluster_id"])
                self.assertAlmostEqual(preds_orig[i]["centroid_distance"], preds_pert[i]["centroid_distance"], places=5)

    def test_reproducibility_fixed_seed(self) -> None:
        m1 = WorkloadKMeansClusterer(n_clusters=3, n_init=10, random_state=42).fit(self.train_feat)
        m2 = WorkloadKMeansClusterer(n_clusters=3, n_init=10, random_state=42).fit(self.train_feat)
        np.testing.assert_allclose(m1.model.cluster_centers_, m2.model.cluster_centers_, atol=1e-6)
        p1, d1 = m1.predict(self.train_feat)
        p2, d2 = m2.predict(self.train_feat)
        np.testing.assert_array_equal(p1, p2)
        np.testing.assert_allclose(d1, d2, atol=1e-6)

    def test_outlier_warning_and_schema_contract(self) -> None:
        model = WorkloadKMeansClusterer(n_clusters=3, random_state=42).fit(self.train_feat)
        with tempfile.TemporaryDirectory() as tmpdir:
            saved = model.save(artifact_dir=tmpdir)
            meta_path = os.path.join(tmpdir, "clustering_metadata.json")
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "validation_p99_centroid_distance": 1.0,
                        "cluster_profiles": {"0": {"descriptive_label": "Regime 0"}},
                    },
                    f,
                )

            predictor = WorkloadClusterPredictor(
                kmeans_path=saved["kmeans_model"],
                scaler_path=saved["scaler"],
                metadata_path=meta_path,
            )
            extreme = _make_synthetic_telemetry(n_steps=25, interval_sec=30, base_cpu=99.0, base_ram=15.0, seed=11)
            out = predictor.predict_latest(extreme)
            validated = WorkloadClusterPrediction(**out)
            self.assertEqual(validated.assignment_type, "unsupervised_kmeans_cluster")
            self.assertTrue(validated.is_distant_outlier)
            self.assertIsNotNone(validated.warning)
            self.assertNotIn("probability", out)
            self.assertNotIn("confidence", out)

    def test_non_900s_divisible_intervals_and_gap_handling(self) -> None:
        """Clustering works on non-900s-dividing intervals and rejects stale-tail gaps."""
        model = WorkloadKMeansClusterer(n_clusters=3, random_state=42).fit(self.train_feat)
        with tempfile.TemporaryDirectory() as tmpdir:
            saved = model.save(artifact_dir=tmpdir)
            meta_path = os.path.join(tmpdir, "clustering_metadata.json")
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "validation_p99_centroid_distance": 5.0,
                        "cluster_profiles": {
                            "0": {"descriptive_label": "C0"},
                            "1": {"descriptive_label": "C1"},
                            "2": {"descriptive_label": "C2"},
                        },
                    },
                    f,
                )

            predictor = WorkloadClusterPredictor(
                kmeans_path=saved["kmeans_model"],
                scaler_path=saved["scaler"],
                metadata_path=meta_path,
            )

            # 1. Intervals that do NOT cleanly divide 900s (e.g., 7s and 45s) -> still valid for 300s clustering
            for bad_horizon_interval, steps in [(7, 60), (45, 14)]:
                hist = _make_synthetic_telemetry(
                    n_steps=steps, interval_sec=bad_horizon_interval, base_cpu=25.0, base_ram=1.2, seed=40
                )
                out = predictor.predict_latest(hist)
                WorkloadClusterPrediction(**out)
                self.assertEqual(pd.Timestamp(out["timestamp"]), pd.Timestamp(hist["timestamp"].max()))

            # 2. Middle gap followed by >= 300s valid recovery segment -> recovers cleanly
            p1 = _make_synthetic_telemetry(n_steps=15, interval_sec=30, base_cpu=20.0, base_ram=1.1, seed=41)
            p2 = _make_synthetic_telemetry(n_steps=15, interval_sec=30, base_cpu=22.0, base_ram=1.1, seed=42)
            p2["timestamp"] = p2["timestamp"] + pd.Timedelta(minutes=30)
            mid_gap = pd.concat([p1, p2], ignore_index=True)
            out_mid = predictor.predict_latest(mid_gap)
            self.assertEqual(pd.Timestamp(out_mid["timestamp"]), pd.Timestamp(mid_gap["timestamp"].max()))

            # 3. Large gap at the end with < 300s post-gap history -> rejects stale tail
            tail_short = _make_synthetic_telemetry(n_steps=4, interval_sec=30, base_cpu=30.0, base_ram=1.3, seed=43)
            tail_short["timestamp"] = tail_short["timestamp"] + pd.Timedelta(minutes=30)
            stale_tail = pd.concat([p1, tail_short], ignore_index=True)
            with self.assertRaises(ValueError):
                predictor.predict_latest(stale_tail)
            with self.assertRaises(ValueError):
                predictor.predict_from_history(stale_tail)

            # 4. Insufficient usable history across both sides of a gap -> raises ValueError
            short1 = _make_synthetic_telemetry(n_steps=6, interval_sec=30, seed=44)
            short2 = _make_synthetic_telemetry(n_steps=6, interval_sec=30, seed=45)
            short2["timestamp"] = short2["timestamp"] + pd.Timedelta(minutes=30)
            with self.assertRaises(ValueError):
                predictor.predict_latest(pd.concat([short1, short2], ignore_index=True))

    def test_production_artifacts_valid_and_loadable(self) -> None:
        kmeans_path = r"ml\artifacts\workload_classification\kmeans_model.joblib"
        scaler_path = r"ml\artifacts\workload_classification\scaler.joblib"
        meta_path = r"ml\artifacts\workload_classification\clustering_metadata.json"
        if not os.path.exists(kmeans_path):
            self.skipTest("Production Phase 4 artifacts not yet generated.")

        with open(meta_path, "r", encoding="utf-8") as f:
            meta_dict = json.load(f)
        meta = WorkloadClusteringMetadata(**meta_dict)
        self.assertGreaterEqual(meta.n_clusters, 2)
        self.assertEqual(meta.feature_names, WorkloadFeatureBuilder.FEATURE_NAMES)

        predictor = WorkloadClusterPredictor(
            kmeans_path=kmeans_path,
            scaler_path=scaler_path,
            metadata_path=meta_path,
        )
        sample_hist = _make_synthetic_telemetry(n_steps=30, interval_sec=30, base_cpu=35.0, base_ram=1.5, seed=99)
        latest = predictor.predict_latest(sample_hist)
        validated = WorkloadClusterPrediction(**latest)
        self.assertGreaterEqual(validated.cluster_id, 0)
        self.assertLess(validated.cluster_id, meta.n_clusters)


if __name__ == "__main__":
    unittest.main()

