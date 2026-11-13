"""FastAPI ML Integration Tests for GreenOps ML API (Phase 5)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.preprocessing import RobustScaler, StandardScaler

from ml.api.dependencies import ARTIFACTS_ROOT, ML_ROOT, MLModelRegistry
from ml.api.main import app, create_app
from ml.inference.forecasting_predictor import PERSISTENCE_RAM_MODEL_VERSION
from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector
from ml.models.anomaly_detection.node_specific_isolation_forest import (
    NodeSpecificIsolationForestDetector,
)
from ml.models.forecasting.random_forest_forecaster import (
    ForecastingFeatureBuilder,
    ResourceRandomForestForecaster,
)
from ml.models.workload_classification.kmeans_clusterer import (
    WorkloadFeatureBuilder,
    WorkloadKMeansClusterer,
)
from ml.tests.test_anomaly_detection import _make_baseline_series
from ml.tests.test_forecasting import _make_synthetic_codef_run
from ml.tests.test_workload_clustering import _make_synthetic_telemetry


def _forecast_payload_points(df: pd.DataFrame) -> list[dict]:
    return [
        {
            "timestamp": pd.Timestamp(row.timestamp).isoformat(),
            "cpu_utilization_pct": float(row.cpu_utilization_pct),
            "mem_used_gib": float(row.mem_used_gib),
        }
        for row in df.itertuples(index=False)
    ]


def _anomaly_payload_points(df: pd.DataFrame) -> list[dict]:
    return [
        {
            "timestamp": pd.Timestamp(row.timestamp).isoformat(),
            "node_id": str(row.node_id),
            "cpu_utilization_pct": float(row.cpu_utilization_pct),
            "mem_available_gb": float(row.mem_available_gb),
            "disk_io_wait": float(row.disk_io_wait),
            "net_in_mbps": float(row.net_in_mbps),
        }
        for row in df.itertuples(index=False)
    ]


class TestGreenOpsMLAPI(unittest.TestCase):
    """Comprehensive API contract, error isolation, and lifecycle tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="greenops_ml_api_test_"))

        # 1. Synthetic Anomaly Detector (Global + Node-Specific)
        n1 = _make_baseline_series(n_rows=120, node_id="N1", seed=1)
        n2 = _make_baseline_series(n_rows=120, node_id="N2", seed=2)
        anom_train = pd.concat([n1, n2], ignore_index=True)

        global_det = IsolationForestDetector(n_estimators=20, max_samples=64, random_state=42).fit(anom_train)
        cls.global_anom_path = Path(global_det.save(artifact_dir=str(cls.tmp_dir / "anomaly"))["model_path"])

        node_det = NodeSpecificIsolationForestDetector(
            n_estimators=20,
            max_samples=64,
            random_state=42,
            fallback_artifact_path=str(cls.global_anom_path),
        ).fit(anom_train)
        cls.node_anom_path = Path(
            node_det.save(artifact_dir=str(cls.tmp_dir / "anomaly" / "node_specific"))["model_path"]
        )

        # 2. Synthetic Forecasters (CPU + Experimental RAM)
        f_builder = ForecastingFeatureBuilder()
        f_df, _ = f_builder.transform_single_run(
            _make_synthetic_codef_run(n_rows=420, interval_sec=5, seed=3),
            include_targets=True,
        )
        cpu_rf = ResourceRandomForestForecaster(
            target_col="target_cpu_15m",
            target_unit="%",
            model_version="rf-cpu-api-test",
            n_estimators=15,
            max_depth=6,
            random_state=42,
        ).fit(f_df, f_df["target_cpu_15m"].to_numpy())
        ram_rf = ResourceRandomForestForecaster(
            target_col="target_ram_15m",
            target_unit="GiB",
            model_version="rf-ram-api-test",
            n_estimators=15,
            max_depth=6,
            random_state=42,
        ).fit(f_df, f_df["target_ram_15m"].to_numpy())

        cls.cpu_fc_path = Path(cpu_rf.save(str(cls.tmp_dir / "forecasting" / "cpu_forecaster.joblib")))
        cls.ram_fc_path = Path(ram_rf.save(str(cls.tmp_dir / "forecasting" / "ram_forecaster.joblib")))
        cls.fc_meta_path = cls.tmp_dir / "forecasting" / "forecasting_metadata.json"
        cls.fc_meta_path.write_text("{}", encoding="utf-8")

        # 3. Synthetic Workload K-Means Clusterer
        w_builder = WorkloadFeatureBuilder()
        w1, _ = w_builder.transform_single_run(_make_synthetic_telemetry(50, base_cpu=15.0, base_ram=1.0, seed=4))
        w2, _ = w_builder.transform_single_run(_make_synthetic_telemetry(50, base_cpu=75.0, base_ram=2.5, seed=5))
        w_train = pd.concat([w1, w2], ignore_index=True)

        km = WorkloadKMeansClusterer(n_clusters=2, n_init=5, random_state=42).fit(w_train)
        km_saved = km.save(artifact_dir=str(cls.tmp_dir / "workload_classification"))
        cls.kmeans_path = Path(km_saved["kmeans_model"])
        cls.scaler_path = Path(km_saved["scaler"])
        cls.kmeans_meta_path = cls.tmp_dir / "workload_classification" / "clustering_metadata.json"
        cls.kmeans_meta_path.write_text(
            json.dumps(
                {
                    "n_clusters": 2,
                    "validation_p99_centroid_distance": 10.0,
                    "cluster_profiles": {
                        "0": {"descriptive_label": "Low CPU / Low RAM (Steady)"},
                        "1": {"descriptive_label": "High CPU / High RAM (Steady)"},
                    },
                }
            ),
            encoding="utf-8",
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def _build_registry(self, **overrides) -> MLModelRegistry:
        params = {
            "anomaly_model_path": self.global_anom_path,
            "node_anomaly_model_path": self.node_anom_path,
            "cpu_forecast_model_path": self.cpu_fc_path,
            "ram_forecast_model_path": self.ram_fc_path,
            "forecast_metadata_path": self.fc_meta_path,
            "kmeans_model_path": self.kmeans_path,
            "kmeans_scaler_path": self.scaler_path,
            "kmeans_metadata_path": self.kmeans_meta_path,
            "enable_experimental_node_if": False,
            "enable_experimental_ram_rf": False,
        }
        params.update(overrides)
        return MLModelRegistry(**params)

    def test_root_path_resolution_points_to_ml_dir(self) -> None:
        self.assertEqual(ML_ROOT.name, "ml")
        self.assertEqual(ARTIFACTS_ROOT, ML_ROOT / "artifacts")

    def test_status_and_all_four_endpoints_with_defaults_and_no_training(self) -> None:
        reg = self._build_registry()
        test_app = create_app(registry=reg)

        with patch.object(IsolationForest, "fit", side_effect=AssertionError("fit called")), \
             patch.object(RandomForestRegressor, "fit", side_effect=AssertionError("fit called")), \
             patch.object(KMeans, "fit", side_effect=AssertionError("fit called")), \
             patch.object(StandardScaler, "fit", side_effect=AssertionError("fit called")), \
             patch.object(RobustScaler, "fit", side_effect=AssertionError("fit called")):
            with TestClient(test_app) as client:
                # 1. GET /api/ml/status
                st = client.get("/api/ml/status")
                self.assertEqual(st.status_code, 200)
                st_body = st.json()
                self.assertEqual(st_body["status"], "healthy")
                self.assertEqual(st_body["runtime"]["recommended_workers"], 1)
                self.assertFalse(st_body["runtime"]["experimental_node_if_enabled"])
                self.assertFalse(st_body["runtime"]["experimental_ram_rf_enabled"])
                for key in ("anomaly_detection", "forecasting", "workload_classification"):
                    self.assertTrue(st_body["models"][key]["loaded"])
                    self.assertFalse(st_body["models"][key]["experimental_loaded"])

                # 2. POST /api/ml/predict (default RAM persistence + allows CPU > 100%)
                hist = _make_synthetic_telemetry(n_steps=25, interval_sec=30, base_cpu=40.0, base_ram=1.5, seed=10)
                hist.loc[hist.index[-1], "cpu_utilization_pct"] = 124.5
                fc_resp = client.post("/api/ml/predict", json={"history": _forecast_payload_points(hist)})
                self.assertEqual(fc_resp.status_code, 200)
                fc_body = fc_resp.json()
                self.assertEqual(fc_body["ram_model_version"], PERSISTENCE_RAM_MODEL_VERSION)
                self.assertEqual(fc_body["cpu_model_version"], "rf-cpu-api-test")
                self.assertAlmostEqual(fc_body["predicted_ram_used_gib"], fc_body["latest_measured_ram_gib"], places=4)
                self.assertAlmostEqual(fc_body["latest_measured_cpu_pct"], 124.5, places=2)

                # 3. POST /api/ml/detect-anomaly (global default, mem_available_gb)
                obs_df = _make_baseline_series(n_rows=5, node_id="N1", seed=12)
                an_resp = client.post("/api/ml/detect-anomaly", json={"observations": _anomaly_payload_points(obs_df)})
                self.assertEqual(an_resp.status_code, 200)
                an_body = an_resp.json()
                self.assertEqual(an_body["model_mode"], "global")
                self.assertEqual(an_body["count"], 5)
                self.assertEqual(an_body["predictions"][0]["model_version"], "iforest-aiclusterkpi-v1.0.0")

                # 4. POST /api/ml/classify (latest vs history + non-900s interval + CPU > 100%)
                cls_hist = _make_synthetic_telemetry(n_steps=16, interval_sec=45, base_cpu=80.0, base_ram=2.4, seed=14)
                cls_hist.loc[cls_hist.index[-1], "cpu_utilization_pct"] = 115.0
                points_json = _forecast_payload_points(cls_hist)

                c_latest = client.post("/api/ml/classify", json={"history": points_json, "return_history": False})
                self.assertEqual(c_latest.status_code, 200)
                self.assertEqual(c_latest.json()["count"], 1)
                self.assertEqual(c_latest.json()["predictions"][0]["assignment_type"], "unsupervised_kmeans_cluster")

                c_all = client.post("/api/ml/classify", json={"history": points_json, "return_history": True})
                self.assertEqual(c_all.status_code, 200)
                c_all_body = c_all.json()
                self.assertEqual(c_all_body["input_observations"], 16)
                # Usable post-warmup points strictly subset input observations and match timestamps cleanly
                self.assertGreater(c_all_body["count"], 0)
                self.assertLess(c_all_body["count"], 16)
                input_ts_set = {pd.Timestamp(pt["timestamp"]) for pt in points_json}
                returned_ts = [pd.Timestamp(p["timestamp"]) for p in c_all_body["predictions"]]
                self.assertTrue(all(ts in input_ts_set for ts in returned_ts))
                self.assertEqual(returned_ts[-1], pd.Timestamp(points_json[-1]["timestamp"]))

    def test_experimental_flags_and_strict_failure_isolation(self) -> None:
        # Corrupt/missing experimental artifacts MUST NOT prevent defaults from loading or serving
        missing_exp_node = self.tmp_dir / "missing_node_if.joblib"
        corrupt_exp_ram = self.tmp_dir / "corrupt_ram_rf.joblib"
        corrupt_exp_ram.write_bytes(b"not-a-valid-joblib-file")

        reg_isolated = self._build_registry(
            node_anomaly_model_path=missing_exp_node,
            ram_forecast_model_path=corrupt_exp_ram,
            enable_experimental_node_if=True,
            enable_experimental_ram_rf=True,
        )
        with TestClient(create_app(registry=reg_isolated)) as client:
            st = client.get("/api/ml/status").json()
            self.assertEqual(st["status"], "healthy")
            self.assertTrue(st["models"]["anomaly_detection"]["loaded"])
            self.assertFalse(st["models"]["anomaly_detection"]["experimental_loaded"])
            self.assertTrue(st["models"]["forecasting"]["loaded"])
            self.assertFalse(st["models"]["forecasting"]["experimental_loaded"])

            # Default endpoints still return 200!
            hist = _make_synthetic_telemetry(n_steps=20, interval_sec=30)
            self.assertEqual(
                client.post("/api/ml/predict", json={"history": _forecast_payload_points(hist)}).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    "/api/ml/detect-anomaly",
                    json={"observations": _anomaly_payload_points(_make_baseline_series(n_rows=3, node_id="N1"))},
                ).status_code,
                200,
            )

            # Explicitly requesting unavailable experimental modes returns sanitized 503
            r_fc_exp = client.post(
                "/api/ml/predict",
                json={"history": _forecast_payload_points(hist), "ram_strategy": "random_forest"},
            )
            self.assertEqual(r_fc_exp.status_code, 503)
            self.assertNotIn(str(self.tmp_dir), r_fc_exp.text)
            self.assertNotIn("Traceback", r_fc_exp.text)

            r_an_exp = client.post(
                "/api/ml/detect-anomaly",
                json={
                    "mode": "node_specific_experimental",
                    "observations": _anomaly_payload_points(_make_baseline_series(n_rows=3, node_id="N1")),
                },
            )
            self.assertEqual(r_an_exp.status_code, 503)
            self.assertNotIn(str(self.tmp_dir), r_an_exp.text)

        # Disabled experimental flags return 400 when requested; enabled valid ones return 200
        with TestClient(create_app(registry=self._build_registry())) as client_off:
            hist = _make_synthetic_telemetry(n_steps=20, interval_sec=30)
            self.assertEqual(
                client_off.post(
                    "/api/ml/predict",
                    json={"history": _forecast_payload_points(hist), "ram_strategy": "random_forest"},
                ).status_code,
                400,
            )
            self.assertEqual(
                client_off.post(
                    "/api/ml/detect-anomaly",
                    json={
                        "mode": "node_specific_experimental",
                        "observations": _anomaly_payload_points(_make_baseline_series(n_rows=3, node_id="N1")),
                    },
                ).status_code,
                400,
            )

        reg_on = self._build_registry(enable_experimental_node_if=True, enable_experimental_ram_rf=True)
        with TestClient(create_app(registry=reg_on)) as client_on:
            hist = _make_synthetic_telemetry(n_steps=20, interval_sec=30)
            r1 = client_on.post(
                "/api/ml/predict",
                json={"history": _forecast_payload_points(hist), "ram_strategy": "random_forest"},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["ram_model_version"], "rf-ram-api-test")

            r2 = client_on.post(
                "/api/ml/detect-anomaly",
                json={
                    "mode": "node_specific_experimental",
                    "observations": _anomaly_payload_points(_make_baseline_series(n_rows=3, node_id="N1")),
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["model_mode"], "node_specific_experimental")

    def test_validation_422_history_400_and_missing_defaults_503(self) -> None:
        with TestClient(create_app(registry=self._build_registry())) as client:
            # 422 on invalid telemetry
            bad_anom = _anomaly_payload_points(_make_baseline_series(n_rows=2, node_id="N1"))
            bad_anom[0]["cpu_utilization_pct"] = 105.0  # > 100 rejected for AIClusterKPI anomaly
            self.assertEqual(
                client.post("/api/ml/detect-anomaly", json={"observations": bad_anom}).status_code,
                422,
            )

            neg_fc = _forecast_payload_points(_make_synthetic_telemetry(n_steps=20, interval_sec=30))
            neg_fc[0]["mem_used_gib"] = -1.0
            self.assertEqual(client.post("/api/ml/predict", json={"history": neg_fc}).status_code, 422)

            # 400 on insufficient history (< 300s)
            short_pts = _forecast_payload_points(_make_synthetic_telemetry(n_steps=6, interval_sec=30))
            self.assertEqual(client.post("/api/ml/predict", json={"history": short_pts}).status_code, 400)
            self.assertEqual(client.post("/api/ml/classify", json={"history": short_pts}).status_code, 400)

            # 400 on stale trailing gap
            p1 = _make_synthetic_telemetry(n_steps=16, interval_sec=30, seed=50)
            p2 = _make_synthetic_telemetry(n_steps=4, interval_sec=30, seed=51)
            p2["timestamp"] = p2["timestamp"] + pd.Timedelta(minutes=30)
            stale_pts = _forecast_payload_points(pd.concat([p1, p2], ignore_index=True))
            r_stale_fc = client.post("/api/ml/predict", json={"history": stale_pts})
            self.assertEqual(r_stale_fc.status_code, 400)
            r_stale_cl = client.post("/api/ml/classify", json={"history": stale_pts})
            self.assertEqual(r_stale_cl.status_code, 400)

        # Missing default artifacts -> degraded status (200) and 503 on inference routes without leaking host paths
        reg_missing = self._build_registry(
            anomaly_model_path=self.tmp_dir / "missing_anom.joblib",
            cpu_forecast_model_path=self.tmp_dir / "missing_cpu.joblib",
            kmeans_model_path=self.tmp_dir / "missing_km.joblib",
        )
        with TestClient(create_app(registry=reg_missing)) as client_down:
            st = client_down.get("/api/ml/status")
            self.assertEqual(st.status_code, 200)
            st_body = st.json()
            self.assertEqual(st_body["status"], "degraded")
            for k in ("anomaly_detection", "forecasting", "workload_classification"):
                self.assertFalse(st_body["models"][k]["loaded"])
                self.assertNotIn(str(self.tmp_dir), st_body["models"][k]["error"] or "")

            pts = _forecast_payload_points(_make_synthetic_telemetry(n_steps=20, interval_sec=30))
            r_p = client_down.post("/api/ml/predict", json={"history": pts})
            r_c = client_down.post("/api/ml/classify", json={"history": pts})
            r_a = client_down.post(
                "/api/ml/detect-anomaly",
                json={"observations": _anomaly_payload_points(_make_baseline_series(n_rows=2, node_id="N1"))},
            )
            self.assertEqual(r_p.status_code, 503)
            self.assertEqual(r_c.status_code, 503)
            self.assertEqual(r_a.status_code, 503)
            for resp in (r_p, r_c, r_a):
                self.assertNotIn(str(self.tmp_dir), resp.text)
                self.assertNotIn("Traceback", resp.text)

    def test_production_app_smoke_with_real_artifacts(self) -> None:
        required = [
            ARTIFACTS_ROOT / "anomaly" / "isolation_forest_pipeline.joblib",
            ARTIFACTS_ROOT / "forecasting" / "cpu_forecaster.joblib",
            ARTIFACTS_ROOT / "workload_classification" / "kmeans_model.joblib",
            ARTIFACTS_ROOT / "workload_classification" / "scaler.joblib",
            ARTIFACTS_ROOT / "workload_classification" / "clustering_metadata.json",
        ]
        if not all(p.exists() for p in required):
            self.skipTest("Production Phase 2-4 artifacts missing.")

        with TestClient(app) as prod_client:
            st = prod_client.get("/api/ml/status")
            self.assertEqual(st.status_code, 200)
            self.assertEqual(st.json()["status"], "healthy")

            hist = _make_synthetic_telemetry(n_steps=25, interval_sec=30, base_cpu=30.0, base_ram=1.4, seed=99)
            pts = _forecast_payload_points(hist)
            self.assertEqual(prod_client.post("/api/ml/predict", json={"history": pts}).status_code, 200)
            self.assertEqual(prod_client.post("/api/ml/classify", json={"history": pts}).status_code, 200)

            anom = _make_baseline_series(n_rows=4, node_id="N1", seed=99)
            self.assertEqual(
                prod_client.post(
                    "/api/ml/detect-anomaly", json={"observations": _anomaly_payload_points(anom)}
                ).status_code,
                200,
            )


if __name__ == "__main__":
    unittest.main()

