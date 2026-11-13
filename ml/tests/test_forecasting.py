"""Focused unit and integration tests for Phase 3 CPU & RAM Resource Forecasting.

Covers:
1. Model loading & artifact schema verification
2. CPU & RAM prediction and measured-vs-predicted separation
3. Exact feature ordering invariance
4. Missing or invalid input handling (incl. insufficient history)
5. Forecast horizon calculation (5s->180, 30s->30) and irregular-gap target alignment
6. Zero accidental training during inference
7. Zero future-data leakage in feature generation and chronological splitting
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from ml.inference.forecasting_predictor import (
    PERSISTENCE_RAM_MODEL_VERSION,
    ResourceForecaster,
)
from ml.models.forecasting.random_forest_forecaster import (
    ForecastingFeatureBuilder,
    ResourceRandomForestForecaster,
)
from ml.schemas.forecasting import ResourceForecastPrediction
from ml.training.pipelines.train_forecasting_models import chronological_zero_overlap_split


def _make_synthetic_codef_run(
    n_rows: int = 360,
    interval_sec: int = 5,
    start: str = "2026-04-01 10:00:00",
    seed: int = 42,
    run_id: str = "run_1",
    experiment: str = "Experiment_2",
) -> pd.DataFrame:
    """Create a smooth synthetic telemetry run suitable for causal lag & 15m target tests."""
    rng = np.random.default_rng(seed)
    ts = pd.date_range(start=start, periods=n_rows, freq=f"{interval_sec}s")
    t_idx = np.arange(n_rows, dtype=np.float64)
    cpu = np.clip(20.0 + 10.0 * np.sin(t_idx / 40.0) + rng.normal(0.0, 0.5, n_rows), 0.1, 100.0)
    ram = np.maximum(1.2 + 0.3 * np.cos(t_idx / 50.0) + rng.normal(0.0, 0.02, n_rows), 0.2)
    return pd.DataFrame(
        {
            "timestamp": ts,
            "experiment": [experiment] * n_rows,
            "run_id": [run_id] * n_rows,
            "workload_type": ["two_stage_mixed"] * n_rows,
            "cpu_utilization_pct": cpu.astype(np.float32),
            "mem_used_gib": ram.astype(np.float32),
        }
    )


class TestResourceForecasting(unittest.TestCase):
    """Test suite for Phase 3 CPU & RAM Random Forest forecasting."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="greenops_rf_forecast_"))
        builder = ForecastingFeatureBuilder()

        train_runs = [
            _make_synthetic_codef_run(n_rows=420, interval_sec=5, start="2026-04-01 08:00:00", seed=1, run_id="r1"),
            _make_synthetic_codef_run(n_rows=420, interval_sec=5, start="2026-04-01 09:00:00", seed=2, run_id="r2"),
        ]
        frames = [builder.transform_single_run(df, include_targets=True)[0] for df in train_runs]
        train_df = pd.concat(frames, ignore_index=True)

        cls.cpu_model = ResourceRandomForestForecaster(
            target_col="target_cpu_15m",
            target_unit="%",
            model_version="rf-cpu-test-v1",
            n_estimators=20,
            max_depth=6,
            random_state=42,
        ).fit(train_df, train_df["target_cpu_15m"].to_numpy())

        cls.ram_model = ResourceRandomForestForecaster(
            target_col="target_ram_15m",
            target_unit="GiB",
            model_version="rf-ram-test-v1",
            n_estimators=20,
            max_depth=6,
            random_state=42,
        ).fit(train_df, train_df["target_ram_15m"].to_numpy())

        cls.cpu_path = cls.cpu_model.save(str(cls.tmp_dir / "cpu_forecaster.joblib"))
        cls.ram_path = cls.ram_model.save(str(cls.tmp_dir / "ram_forecaster.joblib"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_model_loading_and_cpu_ram_prediction(self) -> None:
        """Loaded Joblib models generate schema-valid CPU RF + RAM persistence/RF forecasts."""
        loaded_cpu = ResourceRandomForestForecaster.load(self.cpu_path)
        loaded_ram = ResourceRandomForestForecaster.load(self.ram_path)
        self.assertEqual(loaded_cpu.feature_names, ForecastingFeatureBuilder.FEATURE_NAMES)
        self.assertEqual(loaded_ram.feature_names, ForecastingFeatureBuilder.FEATURE_NAMES)

        history = _make_synthetic_codef_run(
            n_rows=150, interval_sec=5, start="2026-04-02 10:00:00", seed=10, run_id="eval_1"
        )

        # Default persistence mode must work WITHOUT requiring ram_forecaster.joblib
        predictor_pers = ResourceForecaster(
            cpu_model_path=self.cpu_path,
            ram_model_path=str(self.tmp_dir / "nonexistent_ram_forecaster.joblib"),
            metadata_path=str(self.tmp_dir / "missing_metadata.json"),
        )
        out_pers = predictor_pers.forecast(history)
        validated_pers = ResourceForecastPrediction(**out_pers)
        self.assertEqual(validated_pers.ram_model_version, PERSISTENCE_RAM_MODEL_VERSION)
        self.assertEqual(validated_pers.predicted_ram_used_gib, validated_pers.latest_measured_ram_gib)
        self.assertEqual(validated_pers.ram_delta_gib, 0.0)
        self.assertEqual(validated_pers.cpu_model_version, "rf-cpu-test-v1")

        # Experimental random_forest RAM mode remains explicitly selectable
        predictor_rf = ResourceForecaster(
            cpu_model_path=self.cpu_path,
            ram_model_path=self.ram_path,
            metadata_path=str(self.tmp_dir / "missing_metadata.json"),
            ram_strategy="random_forest",
        )
        out = predictor_rf.forecast(history)
        validated = ResourceForecastPrediction(**out)

        self.assertEqual(validated.horizon_minutes, 15)
        self.assertEqual(validated.horizon_steps, 180)
        self.assertEqual(validated.sampling_interval_sec, 5.0)
        self.assertEqual(
            (validated.forecast_target_timestamp - validated.forecast_generated_from_timestamp).total_seconds(),
            900.0,
        )
        self.assertGreaterEqual(validated.predicted_cpu_utilization_pct, 0.0)
        self.assertGreaterEqual(validated.predicted_ram_used_gib, 0.0)
        self.assertEqual(validated.cpu_model_version, "rf-cpu-test-v1")
        self.assertEqual(validated.ram_model_version, "rf-ram-test-v1")

        with self.assertRaises(ValueError):
            ResourceForecaster(ram_strategy="invalid")  # type: ignore[arg-type]

    def test_feature_ordering_enforced(self) -> None:
        """Permuted feature column order in DataFrame yields identical predictions."""
        builder = ForecastingFeatureBuilder()
        df = _make_synthetic_codef_run(n_rows=150, interval_sec=5, seed=11)
        feat_df, _ = builder.transform_single_run(df, include_targets=False)

        preds_orig = self.cpu_model.predict(feat_df[self.cpu_model.feature_names])
        reversed_cols = list(reversed(self.cpu_model.feature_names))
        preds_reordered = self.cpu_model.predict(feat_df[reversed_cols])
        np.testing.assert_allclose(preds_orig, preds_reordered, atol=1e-6)

        with self.assertRaises(ValueError):
            self.cpu_model.predict(feat_df.drop(columns=[self.cpu_model.feature_names[0]]))

    def test_missing_or_invalid_inputs_raise_value_error(self) -> None:
        """Empty DF, missing columns, NaN, negative KPI, bad timestamps, short history fail cleanly."""
        predictor = ResourceForecaster(cpu_model_path=self.cpu_path, ram_model_path=self.ram_path)
        valid = _make_synthetic_codef_run(n_rows=150, interval_sec=5, seed=12)

        with self.assertRaises(ValueError):
            predictor.forecast(valid.iloc[0:0])

        for col in ["timestamp", "cpu_utilization_pct", "mem_used_gib"]:
            with self.subTest(missing=col):
                with self.assertRaises(ValueError):
                    predictor.forecast(valid.drop(columns=[col]))

        nan_df = valid.copy()
        nan_df.loc[5, "cpu_utilization_pct"] = np.nan
        with self.assertRaises(ValueError):
            predictor.forecast(nan_df)

        neg_df = valid.copy()
        neg_df.loc[5, "mem_used_gib"] = -0.5
        with self.assertRaises(ValueError):
            predictor.forecast(neg_df)

        short_df = valid.iloc[:20].copy()  # 95s < 300s causal lag requirement
        with self.assertRaises(ValueError):
            predictor.forecast(short_df)

    def test_horizon_calculation_and_irregular_gap_safety(self) -> None:
        """Verify 5s->180 and 30s->30 steps, and verify gap skips off-horizon targets."""
        self.assertEqual(ForecastingFeatureBuilder.compute_horizon_steps(5.0), 180)
        self.assertEqual(ForecastingFeatureBuilder.compute_horizon_steps(30.0), 30)

        builder = ForecastingFeatureBuilder()
        run_30s = _make_synthetic_codef_run(
            n_rows=120, interval_sec=30, start="2026-04-02 00:00:00", seed=13
        )
        feat_30s, meta_30s = builder.transform_single_run(run_30s, include_targets=True)
        self.assertEqual(meta_30s["sampling_interval_sec"], 30.0)
        self.assertEqual(meta_30s["horizon_steps"], 30)
        deltas = (feat_30s["target_timestamp"] - feat_30s["timestamp"]).dt.total_seconds()
        self.assertTrue(((deltas >= 870.0) & (deltas <= 930.0)).all())

        # Inject a 120s gap in the middle of a 30s run: rows whose +30 index crosses gap must drop
        gapped = run_30s.copy()
        gapped.loc[60:, "timestamp"] = gapped.loc[60:, "timestamp"] + pd.Timedelta(seconds=120)
        feat_gapped, _ = builder.transform_single_run(gapped, include_targets=True)
        gapped_deltas = (feat_gapped["target_timestamp"] - feat_gapped["timestamp"]).dt.total_seconds()
        self.assertTrue(((gapped_deltas >= 870.0) & (gapped_deltas <= 930.0)).all())

    def test_no_accidental_training_during_inference(self) -> None:
        """Inference must never invoke RandomForestRegressor.fit."""
        predictor = ResourceForecaster(cpu_model_path=self.cpu_path, ram_model_path=self.ram_path)
        history = _make_synthetic_codef_run(n_rows=150, interval_sec=5, seed=14)
        with patch.object(
            RandomForestRegressor, "fit", side_effect=AssertionError("fit() called during inference!")
        ):
            out = predictor.forecast(history)
        self.assertIn("predicted_cpu_utilization_pct", out)

        unfitted = ResourceRandomForestForecaster("t", "%", "v0")
        with self.assertRaises(RuntimeError):
            unfitted.predict(pd.DataFrame({"a": [1]}))

    def test_no_future_leakage_in_features_and_splits(self) -> None:
        """Modifying future rows (>t) must not alter features at t; chronological splits never overlap."""
        builder = ForecastingFeatureBuilder()
        base_run = _make_synthetic_codef_run(n_rows=180, interval_sec=5, seed=15)
        perturbed_run = base_run.copy()
        perturbed_run.loc[120:, "cpu_utilization_pct"] = 99.9
        perturbed_run.loc[120:, "mem_used_gib"] = 12.5

        f_base, _ = builder.transform_single_run(base_run, include_targets=False)
        f_pert, _ = builder.transform_single_run(perturbed_run, include_targets=False)

        # Subset up to timestamp of base_run.loc[119] must match identically
        cutoff_ts = base_run.loc[119, "timestamp"]
        s1 = f_base[f_base["timestamp"] <= cutoff_ts][ForecastingFeatureBuilder.FEATURE_NAMES].reset_index(drop=True)
        s2 = f_pert[f_pert["timestamp"] <= cutoff_ts][ForecastingFeatureBuilder.FEATURE_NAMES].reset_index(drop=True)
        pd.testing.assert_frame_equal(s1, s2)

        # Chronological zero-overlap run splitting check
        synth_runs = [
            builder.transform_single_run(
                _make_synthetic_codef_run(
                    n_rows=320,
                    interval_sec=5,
                    start=pd.Timestamp("2026-05-01 00:00:00") + pd.Timedelta(hours=i * 2),
                    seed=100 + i,
                    run_id=f"run_{i:02d}",
                ),
                include_targets=True,
            )[0].assign(experiment="Experiment_2", run_id=f"run_{i:02d}")
            for i in range(10)
        ]
        all_df = pd.concat(synth_runs, ignore_index=True)
        tr, va, te, _ = chronological_zero_overlap_split(all_df)
        self.assertLessEqual(tr["target_timestamp"].max(), va["timestamp"].min())
        self.assertLessEqual(va["target_timestamp"].max(), te["timestamp"].min())

    def test_gap_recovery_and_stale_tail_rejection(self) -> None:
        """Middle gaps recover when >=300s post-gap history exists; stale tails reject cleanly."""
        predictor = ResourceForecaster(cpu_model_path=self.cpu_path)

        # 1. Normal continuous telemetry (30s interval, 25 rows = 720s)
        cont = _make_synthetic_codef_run(n_rows=25, interval_sec=30, start="2026-04-03 10:00:00", seed=20)
        out_cont = predictor.forecast(cont)
        self.assertEqual(
            pd.Timestamp(out_cont["forecast_generated_from_timestamp"]),
            pd.Timestamp(cont["timestamp"].max()),
        )

        # 2. Gap in the middle (1000s > 3*30s) followed by 450s (>= 300s) valid recovery segment
        part1 = _make_synthetic_codef_run(n_rows=16, interval_sec=30, start="2026-04-03 10:00:00", seed=21)
        part2 = _make_synthetic_codef_run(n_rows=16, interval_sec=30, start="2026-04-03 10:30:00", seed=22)
        mid_gapped = pd.concat([part1, part2], ignore_index=True)
        out_mid = predictor.forecast(mid_gapped)
        self.assertEqual(
            pd.Timestamp(out_mid["forecast_generated_from_timestamp"]),
            pd.Timestamp(mid_gapped["timestamp"].max()),
        )

        # 3. Large gap at the end (valid prefix + 120s isolated post-gap tail < 300s) -> must reject
        tail_short = _make_synthetic_codef_run(n_rows=5, interval_sec=30, start="2026-04-03 10:30:00", seed=23)
        stale_tail_df = pd.concat([part1, tail_short], ignore_index=True)
        with self.assertRaises(ValueError):
            predictor.forecast(stale_tail_df)

        # 4. Both pre-gap and post-gap segments < 300s -> insufficient history
        short1 = _make_synthetic_codef_run(n_rows=6, interval_sec=30, start="2026-04-03 10:00:00", seed=24)
        short2 = _make_synthetic_codef_run(n_rows=6, interval_sec=30, start="2026-04-03 10:30:00", seed=25)
        with self.assertRaises(ValueError):
            predictor.forecast(pd.concat([short1, short2], ignore_index=True))

    def test_production_artifacts_if_present(self) -> None:
        """If Phase 3 training pipeline has been executed, load and verify persistence + exp RF modes."""
        cpu_prod = Path("ml/artifacts/forecasting/cpu_forecaster.joblib")
        ram_prod = Path("ml/artifacts/forecasting/ram_forecaster.joblib")
        if not cpu_prod.exists():
            self.skipTest("Phase 3 production CPU forecasting artifact not yet generated.")

        predictor = ResourceForecaster()
        sample = _make_synthetic_codef_run(n_rows=150, interval_sec=5, seed=99)
        res = predictor.forecast(sample)
        ResourceForecastPrediction(**res)
        self.assertEqual(res["cpu_model_version"], "rf-cpu-codef-v1.0.0")
        self.assertEqual(res["ram_model_version"], PERSISTENCE_RAM_MODEL_VERSION)
        self.assertEqual(res["predicted_ram_used_gib"], res["latest_measured_ram_gib"])

        if ram_prod.exists():
            exp_rf = ResourceForecaster(ram_strategy="random_forest")
            res_exp = exp_rf.forecast(sample)
            ResourceForecastPrediction(**res_exp)
            self.assertEqual(res_exp["ram_model_version"], "rf-ram-codef-v1.0.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)

