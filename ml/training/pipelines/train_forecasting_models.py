"""Phase 3 Training & Evaluation Pipeline: CPU & RAM Resource Forecasting.

Uses Phase 1 cleaned CODEF datasets, deduplicates redundant Experiment 3
joinbyfield exports, inspects and enforces per-run verified sampling intervals
(5.0s / 30.0s), generates leakage-free causal features and 15-minute (900s)
targets within isolated run boundaries, performs strict zero-overlap
chronological run splitting, benchmarks RandomForestRegressor against a
persistence baseline for CPU and RAM separately, persists Joblib artifacts and
metadata under ml/artifacts/forecasting/, and saves plots and reports.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from ml.data.adapters.codef_adapter import CODEFAdapter
from ml.evaluation.metrics.forecasting_metrics import (
    evaluate_against_persistence,
    save_forecasting_plots,
    save_forecasting_report,
)
from ml.models.forecasting.random_forest_forecaster import (
    HORIZON_SECONDS,
    ForecastingFeatureBuilder,
    ResourceRandomForestForecaster,
)
from ml.schemas.forecasting import ForecastingMetadata

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _load_clean_codef(processed_csv: Path) -> pd.DataFrame:
    """Load Phase 1 cleaned CODEF dataset, falling back to CODEFAdapter if absent."""
    if processed_csv.exists():
        logger.info("Loading Phase 1 cleaned CODEF data from %s", processed_csv)
        return pd.read_csv(processed_csv, parse_dates=["timestamp"])
    logger.info("Processed CODEF CSV not found; running CODEFAdapter.load_and_clean()")
    adapter = CODEFAdapter()
    return adapter.load_and_clean()["all_experiments"]


def build_leakage_free_codef_dataset(raw_df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Filter valid paired CPU+RAM runs, deduplicate joinbyfield, and compute causal features/targets."""
    paired = raw_df.dropna(subset=["cpu_utilization_pct", "mem_used_gib"]).copy()
    paired["timestamp"] = pd.to_datetime(paired["timestamp"])

    # Remove Experiment 3 joinbyfield duplicate exports that repeat Basic-data series
    is_jbf = paired["workload_type"].astype(str) == "dynamic_joinbyfield"
    dedup_excluded_runs = int(paired.loc[is_jbf, "run_id"].nunique())
    paired = paired.loc[~is_jbf].copy()

    builder = ForecastingFeatureBuilder()
    run_frames: List[pd.DataFrame] = []
    intervals_seen: List[float] = []
    horizon_steps_by_interval: Dict[str, int] = {}
    skipped_runs: List[str] = []

    for (exp, run_id), run_grp in paired.groupby(["experiment", "run_id"], sort=True):
        try:
            feat_df, meta = builder.transform_single_run(run_grp, include_targets=True)
            if feat_df.empty:
                skipped_runs.append(f"{exp}/{run_id} (0 usable rows after 15m horizon & warmup)")
                continue
            feat_df["experiment"] = str(exp)
            feat_df["run_id"] = str(run_id)
            feat_df["workload_type"] = str(run_grp["workload_type"].iloc[0])
            run_frames.append(feat_df)

            dt = meta["sampling_interval_sec"]
            intervals_seen.append(dt)
            horizon_steps_by_interval[f"{int(round(dt))}s"] = meta["horizon_steps"]
        except ValueError as exc:
            skipped_runs.append(f"{exp}/{run_id} ({exc})")

    if not run_frames:
        raise RuntimeError("No usable CODEF runs produced 15-minute forecasting samples.")

    combined = pd.concat(run_frames, ignore_index=True)
    summary = {
        "total_paired_rows_before_features": int(len(paired)),
        "usable_paired_rows_after_warmup_and_horizon": int(len(combined)),
        "unique_paired_runs": int(combined["run_id"].nunique()),
        "dedup_excluded_runs": dedup_excluded_runs,
        "skipped_runs_count": len(skipped_runs),
        "sampling_intervals_sec": sorted(list(set(round(x, 2) for x in intervals_seen))),
        "horizon_steps_by_interval": horizon_steps_by_interval,
        "experiments_used": sorted(combined["experiment"].unique().tolist()),
    }
    return combined, summary


def chronological_zero_overlap_split(
    df: pd.DataFrame,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, Dict[str, Any]]]:
    """Split runs chronologically with strict zero-timestamp-overlap boundaries."""
    runs = (
        df.groupby(["experiment", "run_id"], as_index=False)
        .agg(
            tmin=("timestamp", "min"),
            tmax_feat=("timestamp", "max"),
            tmax_target=("target_timestamp", "max"),
            n_rows=("timestamp", "count"),
        )
        .sort_values(["tmin", "tmax_target", "run_id"])
        .reset_index(drop=True)
    )
    runs["cum_max_target"] = runs["tmax_target"].cummax().shift(1)

    n_runs = len(runs)
    # Candidate cutpoints where earliest timestamp of split >= latest target timestamp of all prior runs
    valid_cuts = runs.index[
        (runs.index > 0) & (runs["tmin"] >= runs["cum_max_target"])
    ].tolist()

    if len(valid_cuts) < 2:
        raise RuntimeError("Insufficient non-overlapping chronological boundaries in CODEF runs.")

    desired_c1 = int(round(train_frac * n_runs))
    desired_c2 = int(round((train_frac + val_frac) * n_runs))

    c1 = min(valid_cuts[:-1], key=lambda idx: abs(idx - desired_c1))
    remaining_cuts = [idx for idx in valid_cuts if idx > c1]
    c2 = min(remaining_cuts, key=lambda idx: abs(idx - desired_c2))

    train_runs = set(runs.iloc[:c1]["run_id"])
    val_runs = set(runs.iloc[c1:c2]["run_id"])
    test_runs = set(runs.iloc[c2:]["run_id"])

    train_df = df[df["run_id"].isin(train_runs)].reset_index(drop=True)
    val_df = df[df["run_id"].isin(val_runs)].reset_index(drop=True)
    test_df = df[df["run_id"].isin(test_runs)].reset_index(drop=True)

    # Strict anti-leakage assertions
    assert train_runs.isdisjoint(val_runs) and train_runs.isdisjoint(test_runs) and val_runs.isdisjoint(test_runs)
    assert train_df["target_timestamp"].max() <= val_df["timestamp"].min()
    assert val_df["target_timestamp"].max() <= test_df["timestamp"].min()

    split_ranges = {
        "train": {
            "runs": int(len(train_runs)),
            "rows": int(len(train_df)),
            "start": train_df["timestamp"].min().isoformat(),
            "end_target": train_df["target_timestamp"].max().isoformat(),
            "experiments": sorted(train_df["experiment"].unique().tolist()),
        },
        "validation": {
            "runs": int(len(val_runs)),
            "rows": int(len(val_df)),
            "start": val_df["timestamp"].min().isoformat(),
            "end_target": val_df["target_timestamp"].max().isoformat(),
            "experiments": sorted(val_df["experiment"].unique().tolist()),
        },
        "test": {
            "runs": int(len(test_runs)),
            "rows": int(len(test_df)),
            "start": test_df["timestamp"].min().isoformat(),
            "end_target": test_df["target_timestamp"].max().isoformat(),
            "experiments": sorted(test_df["experiment"].unique().tolist()),
        },
    }
    return train_df, val_df, test_df, split_ranges


def _select_best_depth_on_validation(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    target_col: str,
    target_unit: str,
    model_version: str,
    depths: Tuple[int, ...] = (8, 12, 16),
) -> Tuple[ResourceRandomForestForecaster, int, List[Dict[str, Any]]]:
    """Select lightweight Random Forest max_depth strictly using Train -> Validation RMSE."""
    y_train = train_df[target_col].to_numpy(dtype=np.float32)
    y_val = val_df[target_col].to_numpy(dtype=np.float32)

    trials: List[Dict[str, Any]] = []
    best_model: ResourceRandomForestForecaster | None = None
    best_depth = depths[0]
    best_rmse = float("inf")

    for d in depths:
        cand = ResourceRandomForestForecaster(
            target_col=target_col,
            target_unit=target_unit,
            model_version=model_version,
            n_estimators=100,
            max_depth=d,
            min_samples_leaf=5,
            max_features="sqrt",
            random_state=42,
            n_jobs=1,
        ).fit(train_df, y_train)
        val_pred = cand.predict(val_df)
        val_rmse = float(np.sqrt(np.mean((y_val - val_pred) ** 2)))
        val_mae = float(np.mean(np.abs(y_val - val_pred)))
        trials.append({"max_depth": d, "val_rmse": round(val_rmse, 6), "val_mae": round(val_mae, 6)})
        if val_rmse < best_rmse:
            best_rmse = val_rmse
            best_depth = d
            best_model = cand

    assert best_model is not None
    return best_model, best_depth, trials


def main() -> None:
    ml_dir = _PROJECT_ROOT / "ml"
    processed_csv = ml_dir / "data" / "processed" / "CODEF" / "all_experiments_cleaned.csv"
    artifact_dir = ml_dir / "artifacts" / "forecasting"
    plots_dir = ml_dir / "evaluation" / "plots"
    reports_dir = ml_dir / "evaluation" / "reports"

    raw_df = _load_clean_codef(processed_csv)
    featured_df, dataset_summary = build_leakage_free_codef_dataset(raw_df)
    logger.info("Usable forecasting dataset: %s", dataset_summary)

    train_df, val_df, test_df, split_ranges = chronological_zero_overlap_split(featured_df)
    logger.info("Chronological zero-overlap splits: %s", split_ranges)

    # Select models strictly on Validation (never touching Test labels)
    logger.info("Training & validating CPU Random Forest models...")
    cpu_model, cpu_best_depth, cpu_trials = _select_best_depth_on_validation(
        train_df,
        val_df,
        target_col="target_cpu_15m",
        target_unit="%",
        model_version="rf-cpu-codef-v1.0.0",
    )
    logger.info("CPU validation trials: %s (selected max_depth=%d)", cpu_trials, cpu_best_depth)

    logger.info("Training & validating RAM Random Forest models...")
    ram_model, ram_best_depth, ram_trials = _select_best_depth_on_validation(
        train_df,
        val_df,
        target_col="target_ram_15m",
        target_unit="GiB",
        model_version="rf-ram-codef-v1.0.0",
    )
    logger.info("RAM validation trials: %s (selected max_depth=%d)", ram_trials, ram_best_depth)

    # Validation metrics (selected model vs persistence baseline)
    cpu_val_eval = evaluate_against_persistence(
        y_true=val_df["target_cpu_15m"].to_numpy(dtype=np.float32),
        y_pred_rf=cpu_model.predict(val_df),
        y_pred_persistence=val_df["cpu_utilization_pct"].to_numpy(dtype=np.float32),
        target_label="cpu_utilization_pct_15m",
        unit="%",
    )
    ram_val_eval = evaluate_against_persistence(
        y_true=val_df["target_ram_15m"].to_numpy(dtype=np.float32),
        y_pred_rf=ram_model.predict(val_df),
        y_pred_persistence=val_df["mem_used_gib"].to_numpy(dtype=np.float32),
        target_label="mem_used_gib_15m",
        unit="GiB",
    )

    # Final held-out Test evaluation (executed once, using Train-fitted models)
    cpu_test_true = test_df["target_cpu_15m"].to_numpy(dtype=np.float32)
    cpu_test_rf = cpu_model.predict(test_df)
    cpu_test_base = test_df["cpu_utilization_pct"].to_numpy(dtype=np.float32)
    cpu_test_eval = evaluate_against_persistence(
        y_true=cpu_test_true,
        y_pred_rf=cpu_test_rf,
        y_pred_persistence=cpu_test_base,
        target_label="cpu_utilization_pct_15m",
        unit="%",
    )

    ram_test_true = test_df["target_ram_15m"].to_numpy(dtype=np.float32)
    ram_test_rf = ram_model.predict(test_df)
    ram_test_base = test_df["mem_used_gib"].to_numpy(dtype=np.float32)
    ram_test_eval = evaluate_against_persistence(
        y_true=ram_test_true,
        y_pred_rf=ram_test_rf,
        y_pred_persistence=ram_test_base,
        target_label="mem_used_gib_15m",
        unit="GiB",
    )

    # Save artifacts via Joblib + metadata JSON
    artifact_dir.mkdir(parents=True, exist_ok=True)
    cpu_path = cpu_model.save(str(artifact_dir / "cpu_forecaster.joblib"))
    ram_path = ram_model.save(str(artifact_dir / "ram_forecaster.joblib"))

    eval_summary = {
        "validation_trials": {"cpu": cpu_trials, "ram": ram_trials},
        "validation_evaluation": {"cpu": cpu_val_eval, "ram": ram_val_eval},
        "test_evaluation": {"cpu": cpu_test_eval, "ram": ram_test_eval},
    }

    metadata = ForecastingMetadata(
        cpu_model_version=cpu_model.model_version,
        ram_model_version=ram_model.model_version,
        created_at=datetime.now(timezone.utc).isoformat(),
        experiments_used=dataset_summary["experiments_used"],
        target_variables={
            "cpu_forecaster": "target_cpu_15m (%)",
            "ram_forecaster": "target_ram_15m (GiB)",
        },
        forecast_horizon_minutes=15,
        forecast_horizon_seconds=int(HORIZON_SECONDS),
        observed_sampling_intervals_sec=dataset_summary["sampling_intervals_sec"],
        horizon_steps_by_interval=dataset_summary["horizon_steps_by_interval"],
        feature_names=list(ForecastingFeatureBuilder.FEATURE_NAMES),
        split_time_ranges=split_ranges,
        hyperparameters={
            "cpu_forecaster": {
                "n_estimators": cpu_model.n_estimators,
                "max_depth": cpu_best_depth,
                "min_samples_leaf": cpu_model.min_samples_leaf,
                "max_features": cpu_model.max_features,
                "random_state": cpu_model.random_state,
                "n_jobs": cpu_model.n_jobs,
            },
            "ram_forecaster": {
                "n_estimators": ram_model.n_estimators,
                "max_depth": ram_best_depth,
                "min_samples_leaf": ram_model.min_samples_leaf,
                "max_features": ram_model.max_features,
                "random_state": ram_model.random_state,
                "n_jobs": ram_model.n_jobs,
            },
        },
        evaluation_metrics=eval_summary,
        preprocessing_requirements=[
            "Chronological timestamp sorting and deduplication within each isolated run_id",
            "Verified positive sampling interval calculation mapped to physical lookbacks (30s..300s lags, 60s..600s trailing stats)",
            "Strict gap isolation (3.0 * sampling_interval_sec) and >= 300s prior history required for inference",
            "Preserve raw percentage (%) for CPU and Gibibytes (GiB) for RAM",
        ],
    )
    meta_path = artifact_dir / "forecasting_metadata.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata.model_dump(), f, indent=2)

    # Save plots and reports
    plot_paths = save_forecasting_plots(
        cpu_true=cpu_test_true,
        cpu_rf=cpu_test_rf,
        cpu_base=cpu_test_base,
        ram_true=ram_test_true,
        ram_rf=ram_test_rf,
        ram_base=ram_test_base,
        cpu_eval=cpu_test_eval,
        ram_eval=ram_test_eval,
        plots_dir=str(plots_dir),
    )
    report_payload = {
        "dataset_summary": dataset_summary,
        "split_time_ranges": split_ranges,
        **eval_summary,
        "saved_artifacts": {
            "cpu_model": cpu_path,
            "ram_model": ram_path,
            "metadata": str(meta_path),
        },
        "saved_plots": plot_paths,
    }
    report_paths = save_forecasting_report(report_payload, reports_dir=str(reports_dir))

    logger.info("=== PHASE 3 TEST RESULTS ===")
    logger.info(
        "CPU Test -> Baseline MAE=%.4f, RMSE=%.4f, R2=%.4f | RF MAE=%.4f, RMSE=%.4f, R2=%.4f",
        cpu_test_eval["persistence_baseline"]["mae"],
        cpu_test_eval["persistence_baseline"]["rmse"],
        cpu_test_eval["persistence_baseline"]["r2"],
        cpu_test_eval["random_forest"]["mae"],
        cpu_test_eval["random_forest"]["rmse"],
        cpu_test_eval["random_forest"]["r2"],
    )
    logger.info(
        "RAM Test -> Baseline MAE=%.4f, RMSE=%.4f, R2=%.4f | RF MAE=%.4f, RMSE=%.4f, R2=%.4f",
        ram_test_eval["persistence_baseline"]["mae"],
        ram_test_eval["persistence_baseline"]["rmse"],
        ram_test_eval["persistence_baseline"]["r2"],
        ram_test_eval["random_forest"]["mae"],
        ram_test_eval["random_forest"]["rmse"],
        ram_test_eval["random_forest"]["r2"],
    )
    logger.info("Reports saved: %s", report_paths)


if __name__ == "__main__":
    main()

