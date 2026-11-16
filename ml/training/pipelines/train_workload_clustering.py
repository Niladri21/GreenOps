"""End-to-End Phase 4 Training & Evaluation Pipeline: K-Means Workload Clustering.

Reuses Phase 1 processed CODEF telemetry and Phase 3 zero-overlap chronological
splitting / causal feature engineering without modifying any earlier phase.
Trains StandardScaler + KMeans strictly on the training split, sweeps K=2..8
across Train and Validation, calibrates the validation 99th-percentile centroid
distance threshold, evaluates once on held-out Test, and saves artifacts,
7 visualizations, and structured reports inside ml/.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

from ml.evaluation.metrics.clustering_metrics import (
    compute_clustering_metrics,
    evaluate_k_range,
    profile_clusters,
    save_clustering_plots,
    save_clustering_report,
    select_optimal_k,
)
from ml.models.workload_classification.kmeans_clusterer import (
    WorkloadFeatureBuilder,
    WorkloadKMeansClusterer,
)
from ml.schemas.workload_classification import WorkloadClusteringMetadata
from ml.training.pipelines.train_forecasting_models import (
    _load_clean_codef,
    chronological_zero_overlap_split,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def build_clustering_codef_dataset(raw_df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Filter paired CPU+RAM CODEF telemetry, deduplicate joinbyfield, and extract causal features."""
    paired = raw_df.dropna(subset=["cpu_utilization_pct", "mem_used_gib"]).copy()
    paired["timestamp"] = pd.to_datetime(paired["timestamp"])

    # Remove Experiment 3 joinbyfield duplicate exports that repeat Basic-data series
    is_jbf = paired["workload_type"].astype(str) == "dynamic_joinbyfield"
    dedup_excluded_runs = int(paired.loc[is_jbf, "run_id"].nunique())
    paired = paired.loc[~is_jbf].copy()

    builder = WorkloadFeatureBuilder()
    run_frames: List[pd.DataFrame] = []
    intervals_seen: List[float] = []
    skipped_runs: List[str] = []

    for (exp, run_id), run_grp in paired.groupby(["experiment", "run_id"], sort=True):
        try:
            feat_df, meta = builder.transform_single_run(run_grp)
            if feat_df.empty:
                skipped_runs.append(f"{exp}/{run_id} (0 usable rows after 300s warmup)")
                continue
            feat_df["experiment"] = str(exp)
            feat_df["run_id"] = str(run_id)
            feat_df["workload_type"] = str(run_grp["workload_type"].iloc[0])
            # Clustering assigns states at timestamp t without forecasting a future horizon
            feat_df["target_timestamp"] = feat_df["timestamp"]
            run_frames.append(feat_df)
            intervals_seen.append(float(meta["sampling_interval_sec"]))
        except ValueError as exc:
            skipped_runs.append(f"{exp}/{run_id} ({exc})")

    if not run_frames:
        raise RuntimeError("No usable CODEF runs produced causal workload clustering features.")

    combined = pd.concat(run_frames, ignore_index=True)
    summary = {
        "total_paired_rows_before_features": int(len(paired)),
        "usable_paired_rows_after_warmup": int(len(combined)),
        "unique_paired_runs": int(combined["run_id"].nunique()),
        "dedup_excluded_runs": dedup_excluded_runs,
        "skipped_runs_count": len(skipped_runs),
        "skipped_runs": skipped_runs,
        "sampling_intervals_sec": sorted(list(set(round(x, 2) for x in intervals_seen))),
        "experiments_used": sorted(combined["experiment"].unique().tolist()),
    }
    return combined, summary


def main() -> None:
    processed_csv = Path(r"ml\data\processed\CODEF\all_experiments_cleaned.csv")
    raw_df = _load_clean_codef(processed_csv)

    full_df, prep_summary = build_clustering_codef_dataset(raw_df)
    logger.info(
        "Built CODEF clustering dataset: %d usable rows across %d unique runs (%s)",
        len(full_df),
        prep_summary["unique_paired_runs"],
        prep_summary["experiments_used"],
    )

    train_df, val_df, test_df, split_ranges = chronological_zero_overlap_split(
        full_df, train_frac=0.70, val_frac=0.15
    )
    feature_cols = WorkloadFeatureBuilder.FEATURE_NAMES
    logger.info(
        "Chronological zero-overlap splits -> train=%d rows (%d runs), val=%d rows (%d runs), test=%d rows (%d runs)",
        len(train_df),
        train_df["run_id"].nunique(),
        len(val_df),
        val_df["run_id"].nunique(),
        len(test_df),
        test_df["run_id"].nunique(),
    )

    # Fit StandardScaler strictly on Train for the K=2..8 sweep
    sweep_scaler = StandardScaler()
    X_train_scaled = sweep_scaler.fit_transform(train_df[feature_cols].to_numpy(dtype=np.float32))
    X_val_scaled = sweep_scaler.transform(val_df[feature_cols].to_numpy(dtype=np.float32))

    logger.info("Evaluating K-Means for K=2..8 on Train and Validation...")
    k_eval_rows = evaluate_k_range(
        X_train_scaled=X_train_scaled,
        X_val_scaled=X_val_scaled,
        k_values=range(2, 9),
        n_init=10,
        random_state=42,
    )
    k_selection = select_optimal_k(k_eval_rows)
    selected_k = int(k_selection["selected_k"])
    logger.info("Model selection chose K=%d: %s", selected_k, k_selection["selection_rationale"])

    # Fit final model strictly on Train
    clusterer = WorkloadKMeansClusterer(
        n_clusters=selected_k,
        n_init=10,
        max_iter=300,
        random_state=42,
    )
    clusterer.fit(train_df[feature_cols])

    # Evaluate final K once across Train, Validation, Test (without tuning on Test)
    tr_labels, tr_dists = clusterer.predict(train_df[feature_cols])
    va_labels, va_dists = clusterer.predict(val_df[feature_cols])
    te_labels, te_dists = clusterer.predict(test_df[feature_cols])

    X_tr_final = clusterer.transform_scaled(train_df[feature_cols])
    X_va_final = clusterer.transform_scaled(val_df[feature_cols])
    X_te_final = clusterer.transform_scaled(test_df[feature_cols])

    val_p99_dist = round(float(np.quantile(va_dists, 0.99)), 6)
    test_outlier_rate = round(float(100.0 * np.mean(te_dists > val_p99_dist)), 4)

    final_metrics = {
        "train": compute_clustering_metrics(
            X_tr_final, tr_labels, inertia=float(clusterer.model.inertia_), random_state=42
        ),
        "validation": compute_clustering_metrics(
            X_va_final,
            va_labels,
            inertia=float(np.sum(va_dists ** 2)),
            random_state=42,
        ),
        "test": compute_clustering_metrics(
            X_te_final,
            te_labels,
            inertia=float(np.sum(te_dists ** 2)),
            random_state=42,
        ),
        "centroid_distance_summary": {
            "train_mean": round(float(np.mean(tr_dists)), 6),
            "train_p95": round(float(np.quantile(tr_dists, 0.95)), 6),
            "validation_mean": round(float(np.mean(va_dists)), 6),
            "validation_p99": val_p99_dist,
            "test_mean": round(float(np.mean(te_dists)), 6),
            "test_p99": round(float(np.quantile(te_dists, 0.99)), 6),
            "test_pct_above_val_p99": test_outlier_rate,
        },
    }

    # Global statistical reference quartiles strictly from Train split
    global_ref_stats = {
        "cpu_p25": float(np.quantile(train_df["cpu_utilization_pct"], 0.25)),
        "cpu_p75": float(np.quantile(train_df["cpu_utilization_pct"], 0.75)),
        "ram_p25": float(np.quantile(train_df["mem_used_gib"], 0.25)),
        "ram_p75": float(np.quantile(train_df["mem_used_gib"], 0.75)),
        "cpu_std": float(np.std(train_df["cpu_utilization_pct"])),
    }

    df_all_splits = pd.concat([train_df, val_df, test_df], ignore_index=True)
    all_labels = np.concatenate([tr_labels, va_labels, te_labels])

    profiles_train = profile_clusters(train_df, tr_labels, global_ref_stats)
    profiles_all = profile_clusters(df_all_splits, all_labels, global_ref_stats)

    centroids_scaled, centroids_orig = clusterer.get_centroids_tables()

    artifact_dir = r"ml\artifacts\workload_classification"
    saved_models = clusterer.save(artifact_dir=artifact_dir)

    limitations = [
        "K-Means uses unsupervised Euclidean clustering on 9 telemetry features; cluster IDs do not equate to supervised application labels without external workload tags.",
        "StandardScaler parameters and K-Means centroids were fit strictly on the chronological Train split (85 runs across Experiments 1-3); chronological Validation and Test splits belong to later Experiment 3 runs.",
        "Hard cluster boundaries can misassign transitional ramping periods between steady operating regimes.",
        "Telemetry points with centroid distances exceeding the validation 99th-percentile threshold should be treated as out-of-distribution/novel regimes rather than reliable cluster matches.",
    ]

    metadata = WorkloadClusteringMetadata(
        algorithm="KMeans",
        model_version=clusterer.MODEL_VERSION,
        created_at=datetime.now(timezone.utc).isoformat(),
        n_clusters=selected_k,
        hyperparameters={
            "n_clusters": selected_k,
            "n_init": 10,
            "max_iter": 300,
            "random_state": 42,
            "init": "k-means++",
        },
        scaling_method="StandardScaler",
        feature_names=feature_cols,
        removed_features_rationale=WorkloadFeatureBuilder.REMOVED_FEATURES_RATIONALE,
        training_data_description={
            "dataset": "CODEF (all_experiments_cleaned.csv)",
            "preprocessing": prep_summary,
            "split_counts": {
                "train_rows": int(len(train_df)),
                "train_runs": int(train_df["run_id"].nunique()),
                "validation_rows": int(len(val_df)),
                "validation_runs": int(val_df["run_id"].nunique()),
                "test_rows": int(len(test_df)),
                "test_runs": int(test_df["run_id"].nunique()),
                "total_clustered_rows": int(len(df_all_splits)),
            },
            "train_reference_quantiles": {k: round(v, 4) for k, v in global_ref_stats.items()},
        },
        split_time_ranges=split_ranges,
        centroids_scaled=centroids_scaled,
        centroids_original_units=centroids_orig,
        validation_p99_centroid_distance=val_p99_dist,
        evaluation_metrics={
            "k_sweep": k_eval_rows,
            "k_selection": k_selection,
            "final_k_metrics": final_metrics,
        },
        cluster_profiles=profiles_all,
        limitations=limitations,
    )

    os.makedirs(artifact_dir, exist_ok=True)
    meta_path = os.path.join(artifact_dir, "clustering_metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata.model_dump(), f, indent=2)

    plots = save_clustering_plots(
        k_eval_rows=k_eval_rows,
        selected_k=selected_k,
        df_all=df_all_splits,
        cluster_ids=all_labels,
        centroids_orig=centroids_orig,
        cluster_profiles=profiles_all,
        plots_dir=r"ml\evaluation\plots",
    )

    report_payload: Dict[str, Any] = {
        "model_version": clusterer.MODEL_VERSION,
        "selected_k": selected_k,
        "k_selection": k_selection,
        "k_sweep": k_eval_rows,
        "final_k_metrics": final_metrics,
        "split_time_ranges": split_ranges,
        "training_data_description": metadata.training_data_description,
        "centroids_scaled": centroids_scaled,
        "centroids_original_units": centroids_orig,
        "cluster_profiles_train": profiles_train,
        "cluster_profiles_all": profiles_all,
        "artifacts": {**saved_models, "metadata": meta_path},
        "plots": plots,
    }
    reports = save_clustering_report(report_payload, reports_dir=r"ml\evaluation\reports")

    logger.info("Saved Phase 4 artifacts: %s", {**saved_models, "metadata": meta_path})
    logger.info("Saved %d Phase 4 plots: %s", len(plots), list(plots.values()))
    logger.info("Saved Phase 4 reports: %s", reports)


if __name__ == "__main__":
    main()

