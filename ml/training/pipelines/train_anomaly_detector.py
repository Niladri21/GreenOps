"""Phase 2 Isolation Forest anomaly detection training and evaluation pipeline.

Uses Phase 1 AIClusterKPI processed datasets or raw adapter loaders, validates
temporal stability strictly on train1 -> train2 without touching held-out test
labels, trains the production IsolationForestDetector on train1 + train2, saves
Joblib artifacts and metadata under ml/artifacts/anomaly/, aligns groundtruth.csv
to node-level test observations, and generates evaluation metrics, plots, and reports.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd

# Ensure project root is importable when executed as a standalone script
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.evaluation.metrics.anomaly_metrics import (
    evaluate_anomaly_predictions,
    save_evaluation_plots,
    save_evaluation_report,
)
from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _load_or_prepare_node_datasets(
    raw_dir: Path,
    processed_dir: Path,
) -> Dict[str, pd.DataFrame]:
    """Load train1, train2, test node-level dataframes and groundtruth intervals.

    Reuses Phase 1 AIClusterKPIAdapter cleaning & node-level melting so units,
    gap handling, and schemas stay 100% consistent.
    """
    adapter = AIClusterKPIAdapter(raw_data_dir=str(raw_dir))

    # Prefer Phase 1 cleaned CSVs if present to save RAM/time, else clean from raw
    train1_clean_path = processed_dir / "train1_cleaned.csv"
    train2_clean_path = processed_dir / "train2_cleaned.csv"
    test_clean_path = processed_dir / "test_cleaned.csv"
    gt_clean_path = processed_dir / "groundtruth_cleaned.csv"

    if (
        train1_clean_path.exists()
        and train2_clean_path.exists()
        and test_clean_path.exists()
        and gt_clean_path.exists()
    ):
        logger.info("Loading Phase 1 cleaned CSVs from %s", processed_dir)
        train1_wide = pd.read_csv(train1_clean_path, parse_dates=["timestamp"])
        train2_wide = pd.read_csv(train2_clean_path, parse_dates=["timestamp"])
        test_wide = pd.read_csv(test_clean_path, parse_dates=["timestamp"])
        groundtruth_df = pd.read_csv(
            gt_clean_path, parse_dates=["start_time", "end_time"]
        )
    else:
        logger.info("Phase 1 cleaned CSVs not found; loading via AIClusterKPIAdapter")
        cleaned = adapter.load_and_clean()
        train1_wide = cleaned["train1"]
        train2_wide = cleaned["train2"]
        test_wide = cleaned["test"]
        groundtruth_df = cleaned["groundtruth"]

    train1_node = adapter.melt_to_node_level(train1_wide)
    train2_node = adapter.melt_to_node_level(train2_wide)
    test_node = adapter.melt_to_node_level(test_wide)

    return {
        "train1_node": train1_node,
        "train2_node": train2_node,
        "test_node": test_node,
        "groundtruth": groundtruth_df,
    }


def _run_train_only_validation(
    train1_node: pd.DataFrame,
    train2_node: pd.DataFrame,
    contamination: float = 0.02,
    n_estimators: int = 200,
    max_samples: int = 256,
    random_state: int = 42,
) -> Dict[str, Any]:
    """Validate baseline stability chronologically from train1 -> train2.

    Zero test labels or test observations are touched during model selection.
    """
    logger.info(
        "Running train-only chronological stability check (train1=%d -> train2=%d)...",
        len(train1_node),
        len(train2_node),
    )
    val_detector = IsolationForestDetector(
        n_estimators=n_estimators,
        max_samples=max_samples,
        contamination=contamination,
        random_state=random_state,
    )
    val_detector.fit(train1_node, training_datasets=["train1"])

    preds_tr1 = val_detector.predict_df(train1_node)
    preds_tr2 = val_detector.predict_df(train2_node)

    tr1_rate = float(preds_tr1["anomaly_flag"].mean())
    tr2_rate = float(preds_tr2["anomaly_flag"].mean())

    tr2_by_node = (
        preds_tr2.groupby("node_id")["anomaly_flag"].mean().round(5).to_dict()
    )

    summary: Dict[str, Any] = {
        "strategy": "Chronological baseline stability (train1 fit -> train2 validation)",
        "train1_rows": int(len(train1_node)),
        "train2_rows": int(len(train2_node)),
        "configured_contamination": float(contamination),
        "train1_flag_rate": round(tr1_rate, 6),
        "train2_flag_rate": round(tr2_rate, 6),
        "flag_rate_shift": round(tr2_rate - tr1_rate, 6),
        "train2_flag_rate_by_node": {str(k): float(v) for k, v in tr2_by_node.items()},
        "train2_severity_counts": {
            str(k): int(v)
            for k, v in preds_tr2["severity"].value_counts().to_dict().items()
        },
        "test_labels_used_in_tuning": False,
    }
    logger.info(
        "Train-only stability: train1 flag rate=%.4f%%, train2 flag rate=%.4f%%",
        tr1_rate * 100.0,
        tr2_rate * 100.0,
    )
    return summary


def main() -> None:
    ml_dir = _PROJECT_ROOT / "ml"
    raw_dir = ml_dir / "data" / "raw" / "AIClusterKPI"
    processed_dir = ml_dir / "data" / "processed" / "AIClusterKPI"
    artifact_dir = ml_dir / "artifacts" / "anomaly"
    plots_dir = ml_dir / "evaluation" / "plots"
    reports_dir = ml_dir / "evaluation" / "reports"

    datasets = _load_or_prepare_node_datasets(raw_dir=raw_dir, processed_dir=processed_dir)
    train1_node = datasets["train1_node"]
    train2_node = datasets["train2_node"]
    test_node = datasets["test_node"]
    groundtruth_df = datasets["groundtruth"]

    # Hyperparameters justified from train1->train2 validation and normal baseline assumptions
    contamination = 0.02
    n_estimators = 200
    max_samples = 256
    random_state = 42

    validation_summary = _run_train_only_validation(
        train1_node=train1_node,
        train2_node=train2_node,
        contamination=contamination,
        n_estimators=n_estimators,
        max_samples=max_samples,
        random_state=random_state,
    )

    # Fit production detector strictly on combined train1 + train2 baseline
    train_combined = pd.concat([train1_node, train2_node], ignore_index=True)
    logger.info(
        "Fitting final IsolationForestDetector on train1 + train2 (%d node-rows)...",
        len(train_combined),
    )
    detector = IsolationForestDetector(
        n_estimators=n_estimators,
        max_samples=max_samples,
        contamination=contamination,
        random_state=random_state,
        max_gap_seconds=180.0,
    )
    detector.fit(train_combined, training_datasets=["train1", "train2"])

    saved_artifacts = detector.save(artifact_dir=str(artifact_dir))
    logger.info("Saved model artifacts: %s", saved_artifacts)

    # Reload from disk to verify persistence and perform held-out test evaluation
    loaded_detector = IsolationForestDetector.load(
        saved_artifacts["model_path"]
    )
    test_aligned = AIClusterKPIAdapter.align_groundtruth_node_level(
        test_node, groundtruth_df
    )
    test_preds = loaded_detector.predict_df(test_aligned, preserve_input_order=True)

    y_true = test_aligned["gt_is_anomaly"].to_numpy(dtype=np.int32)
    y_pred = test_preds["anomaly_flag"].to_numpy(dtype=np.int32)
    scores = test_preds["anomaly_score"].to_numpy(dtype=np.float32)
    events = test_aligned["gt_event"]

    metrics = evaluate_anomaly_predictions(
        y_true=y_true,
        y_pred=y_pred,
        anomaly_scores=scores,
        events=events,
    )
    plot_paths = save_evaluation_plots(
        y_true=y_true,
        anomaly_scores=scores,
        events=events,
        plots_dir=str(plots_dir),
    )
    report_paths = save_evaluation_report(
        metrics=metrics,
        validation_summary=validation_summary,
        reports_dir=str(reports_dir),
    )

    logger.info("=== HELD-OUT TEST EVALUATION COMPLETE ===")
    logger.info(
        "Precision=%.4f | Recall=%.4f | F1=%.4f | FPR=%.4f | AP=%.4f",
        metrics["precision"],
        metrics["recall"],
        metrics["f1_score"],
        metrics["false_positive_rate"],
        metrics["average_precision"],
    )
    logger.info("Confusion Matrix: %s", metrics["confusion_matrix"])
    logger.info("Plots saved: %s", plot_paths)
    logger.info("Reports saved: %s", report_paths)


if __name__ == "__main__":
    main()
