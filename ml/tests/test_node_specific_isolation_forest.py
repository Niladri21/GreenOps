"""Minimal unit tests for Phase 2.1 Node-Specific Isolation Forest investigation."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector
from ml.models.anomaly_detection.node_specific_isolation_forest import (
    NodeSpecificIsolationForestDetector,
)
from ml.schemas.anomaly import AnomalyPrediction
from ml.tests.test_anomaly_detection import _make_baseline_series


class TestNodeSpecificIsolationForest(unittest.TestCase):
    """Tests for per-node Isolation Forest wrapper and fallback preservation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="greenops_node_if_"))
        n1_df = _make_baseline_series(n_rows=200, node_id="N1", seed=10)
        n2_df = _make_baseline_series(n_rows=200, node_id="N2", seed=20)
        n2_df["mem_available_gb"] += 40.0  # Distinct node baseline
        cls.train_df = pd.concat([n1_df, n2_df], ignore_index=True)

        cls.detector = NodeSpecificIsolationForestDetector(
            n_estimators=50,
            max_samples=128,
            contamination=0.02,
            random_state=42,
        ).fit(cls.train_df, training_datasets=["synthetic_train"])
        saved = cls.detector.save(artifact_dir=str(cls.tmp_dir))
        cls.model_path = Path(saved["model_path"])
        cls.metadata_path = Path(saved["metadata_path"])

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_per_node_models_created_and_saved_separately(self) -> None:
        self.assertEqual(sorted(self.detector.node_detectors.keys()), ["N1", "N2"])
        self.assertTrue(self.model_path.exists())
        self.assertTrue(self.metadata_path.exists())

    def test_load_predict_and_preserve_order(self) -> None:
        loaded = NodeSpecificIsolationForestDetector.load(str(self.model_path))
        n1_eval = _make_baseline_series(n_rows=30, node_id="N1", seed=31)
        n2_eval = _make_baseline_series(n_rows=30, node_id="N2", seed=32)
        n2_eval["mem_available_gb"] += 40.0

        mixed = pd.concat([n1_eval, n2_eval], ignore_index=True).sample(
            frac=1.0, random_state=7
        ).reset_index(drop=True)

        records = loaded.predict_records(mixed)
        self.assertEqual(len(records), len(mixed))
        for i, rec in enumerate(records):
            validated = AnomalyPrediction(**rec)
            self.assertEqual(validated.node_id, str(mixed.loc[i, "node_id"]))
            self.assertEqual(
                validated.model_version, NodeSpecificIsolationForestDetector.MODEL_VERSION
            )

    def test_unseen_node_raises_without_fallback_and_uses_fallback_when_present(self) -> None:
        unseen = _make_baseline_series(n_rows=10, node_id="N99", seed=99)
        with self.assertRaises(ValueError):
            self.detector.predict_df(unseen)

        prod_global = Path("ml/artifacts/anomaly/isolation_forest_pipeline.joblib")
        if prod_global.exists():
            with_fb = NodeSpecificIsolationForestDetector(
                n_estimators=50,
                max_samples=128,
                contamination=0.02,
                random_state=42,
                fallback_artifact_path=str(prod_global),
            ).fit(self.train_df, training_datasets=["synthetic_train"])
            fb_preds = with_fb.predict_df(unseen)
            self.assertEqual(len(fb_preds), 10)
            self.assertTrue(str(fb_preds["model_version"].iloc[0]).endswith("-fallback"))

    def test_relative_fallback_resolution_when_host_path_missing(self) -> None:
        """If saved fallback_artifact_path is from another host, load() resolves sibling global fallback."""
        with tempfile.TemporaryDirectory() as root_str:
            root = Path(root_str)
            sub = root / "node_specific"
            global_det = IsolationForestDetector(n_estimators=20, max_samples=64, random_state=42).fit(
                self.train_df, training_datasets=["synthetic_train"]
            )
            global_det.save(artifact_dir=str(root))

            node_det = NodeSpecificIsolationForestDetector(
                n_estimators=20,
                max_samples=64,
                random_state=42,
                fallback_artifact_path=r"C:\NonExistentHost\GreenOps\ml\artifacts\anomaly\isolation_forest_pipeline.joblib",
            ).fit(self.train_df, training_datasets=["synthetic_train"])
            saved_node = node_det.save(artifact_dir=str(sub))

            reloaded = NodeSpecificIsolationForestDetector.load(saved_node["model_path"])
            self.assertEqual(
                Path(str(reloaded.fallback_artifact_path)).resolve(),
                (root / "isolation_forest_pipeline.joblib").resolve(),
            )
            unseen = _make_baseline_series(n_rows=10, node_id="N99", seed=55)
            fb_preds = reloaded.predict_df(unseen)
            self.assertEqual(len(fb_preds), 10)
            self.assertTrue(str(fb_preds["model_version"].iloc[0]).endswith("-fallback"))

    def test_production_artifacts_separated_and_global_preserved(self) -> None:
        global_path = Path("ml/artifacts/anomaly/isolation_forest_pipeline.joblib")
        node_path = Path("ml/artifacts/anomaly/node_specific/node_specific_isolation_forest.joblib")
        self.assertTrue(global_path.exists(), "Original Phase 2 global artifact must remain intact.")
        if not node_path.exists():
            self.skipTest("Phase 2.1 node-specific artifact not yet generated.")

        loaded_node = NodeSpecificIsolationForestDetector.load(str(node_path))
        self.assertEqual(
            sorted(loaded_node.node_detectors.keys()),
            ["N1", "N2", "N3", "N4", "N6", "N7", "N8"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

