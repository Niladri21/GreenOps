"""Phase 2.1 Investigation: Global vs Node-Specific Isolation Forest Comparison.

Reuses Phase 1/2 loaders, schemas, feature pipelines, and evaluation metrics.
Strictly follows Phase 2.1 validation rules:
- Fits only on train1 and evaluates chronologically on train2 (no P/R/F1 on train1/train2).
- Retains identical 15 features and hyperparameters for fair comparison.
- Investigates N3 and N4 flag rates across Global vs Node-Specific models.
- Never uses test.csv or groundtruth.csv for model/feature/threshold selection.
- Preserves original Phase 2 artifacts/reports and saves separate Phase 2.1 outputs.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.evaluation.metrics.anomaly_metrics import evaluate_anomaly_predictions
from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector
from ml.models.anomaly_detection.node_specific_isolation_forest import (
    NodeSpecificIsolationForestDetector,
)
from ml.training.pipelines.train_anomaly_detector import _load_or_prepare_node_datasets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _per_node_flag_table(
    df: pd.DataFrame,
    preds_global: pd.DataFrame,
    preds_node: pd.DataFrame,
) -> Dict[str, Dict[str, float]]:
    """Compute per-node anomaly flag rates from aligned prediction DataFrames."""
    rows: Dict[str, Dict[str, float]] = {}
    nodes = sorted(df["node_id"].astype(str).unique())
    for node in nodes:
        mask_g = preds_global["node_id"].astype(str) == node
        mask_n = preds_node["node_id"].astype(str) == node
        rows[node] = {
            "rows": int(mask_g.sum()),
            "global_flag_rate": round(float(preds_global.loc[mask_g, "anomaly_flag"].mean()), 6),
            "node_specific_flag_rate": round(float(preds_node.loc[mask_n, "anomaly_flag"].mean()), 6),
        }
    return rows


def _investigate_n3_n4_drift(
    train1_node: pd.DataFrame,
    train2_node: pd.DataFrame,
    global_preds_tr2: pd.DataFrame,
    node_preds_tr2: pd.DataFrame,
) -> Dict[str, Any]:
    """Inspect why N3 and N4 exhibit high flag rates under global and/or per-node models."""
    kpis = ["cpu_utilization_pct", "mem_available_gb", "disk_io_wait", "net_in_mbps"]

    # Compare each node's train1 median & IQR against the global pooled train1 median & IQR
    pool_stats: Dict[str, Dict[str, float]] = {}
    for k in kpis:
        q25, q50, q75 = np.quantile(train1_node[k].to_numpy(dtype=np.float64), [0.25, 0.5, 0.75])
        pool_stats[k] = {"median": round(float(q50), 4), "iqr": round(float(q75 - q25), 4)}

    per_node_diagnostics: Dict[str, Any] = {}
    for node in sorted(train1_node["node_id"].astype(str).unique()):
        n_tr1 = train1_node[train1_node["node_id"].astype(str) == node]
        n_tr2 = train2_node[train2_node["node_id"].astype(str) == node]

        kpi_summary: Dict[str, Any] = {}
        for k in kpis:
            tr1_vals = n_tr1[k].to_numpy(dtype=np.float64)
            tr2_vals = n_tr2[k].to_numpy(dtype=np.float64)
            q25_1, q50_1, q75_1 = np.quantile(tr1_vals, [0.25, 0.5, 0.75])
            q25_2, q50_2, q75_2 = np.quantile(tr2_vals, [0.25, 0.5, 0.75])
            pool_iqr = max(pool_stats[k]["iqr"], 1e-6)
            kpi_summary[k] = {
                "train1_median": round(float(q50_1), 4),
                "train1_iqr": round(float(q75_1 - q25_1), 4),
                "train2_median": round(float(q50_2), 4),
                "train2_iqr": round(float(q75_2 - q25_2), 4),
                "median_drift_tr2_minus_tr1": round(float(q50_2 - q50_1), 4),
                "train1_iqr_ratio_vs_pool": round(float((q75_1 - q25_1) / pool_iqr), 4),
                "train1_median_shift_in_pool_iqr": round(
                    float((q50_1 - pool_stats[k]["median"]) / pool_iqr), 4
                ),
            }

        mask_g = global_preds_tr2["node_id"].astype(str) == node
        mask_n = node_preds_tr2["node_id"].astype(str) == node
        per_node_diagnostics[node] = {
            "train2_global_flag_rate": round(float(global_preds_tr2.loc[mask_g, "anomaly_flag"].mean()), 6),
            "train2_node_specific_flag_rate": round(float(node_preds_tr2.loc[mask_n, "anomaly_flag"].mean()), 6),
            "kpis": kpi_summary,
        }

    return {
        "global_train1_pooled_stats": pool_stats,
        "per_node_diagnostics": per_node_diagnostics,
    }


def _build_markdown_report(summary: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# GreenOps Phase 2.1 — Global vs Node-Specific Isolation Forest Comparison",
        "",
        "## 1. Experimental Protocol (Validation Rules Compliant)",
        "- **Identical Feature Set**: Retained the exact 15 features from `AnomalyFeatureBuilder.FEATURE_COLS`.",
        "- **Identical Hyperparameters**: `n_estimators=200`, `max_samples=256`, `contamination=0.02`, `random_state=42`, `RobustScaler`.",
        "- **Strict Chronological Validation**: Fitted strictly on `train1` and evaluated flag stability on `train2` (zero precision/recall/F1 calculated on unlabelled `train1`/`train2`; zero `test.csv`/`groundtruth.csv` leakage into tuning).",
        "",
        "## 2. Per-Node `train1` -> `train2` Flag-Rate & Stability Table",
        "",
        "| Node | `train1` Rows | Global `train1` Rate | Global `train2` Rate | Global Shift | Node-Specific `train1` Rate | Node-Specific `train2` Rate | Node-Specific Shift |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    table = summary["train1_to_train2_comparison"]["per_node_table"]
    for node, row in sorted(table.items()):
        lines.append(
            f"| {node} | {row['train1_rows']:,} | "
            f"{row['global_train1_rate']*100:.2f}% | {row['global_train2_rate']*100:.2f}% | "
            f"{row['global_shift']*100:+.2f}% | "
            f"{row['node_specific_train1_rate']*100:.2f}% | {row['node_specific_train2_rate']*100:.2f}% | "
            f"{row['node_specific_shift']*100:+.2f}% |"
        )

    agg = summary["train1_to_train2_comparison"]["aggregate"]
    lines.extend([
        f"| **Overall / Pooled** | {agg['train1_total_rows']:,} | "
        f"**{agg['global_train1_rate']*100:.2f}%** | **{agg['global_train2_rate']*100:.2f}%** | "
        f"**{agg['global_shift']*100:+.2f}%** | "
        f"**{agg['node_specific_train1_rate']*100:.2f}%** | **{agg['node_specific_train2_rate']*100:.2f}%** | "
        f"**{agg['node_specific_shift']*100:+.2f}%** |",
        "",
        "## 3. Investigation of `N3` and `N4` Flag Rates (`train1` -> `train2`)",
        "",
    ])

    diag = summary["n3_n4_investigation"]["per_node_diagnostics"]
    for focus_node in ["N3", "N4"]:
        d = diag[focus_node]
        lines.append(
            f"### Node `{focus_node}` "
            f"(Global `train2`: {d['train2_global_flag_rate']*100:.2f}% vs "
            f"Node-Specific `train2`: {d['train2_node_specific_flag_rate']*100:.2f}%)"
        )
        lines.append("| KPI | `train1` Median | `train2` Median | Drift | `train1` IQR | `train1` IQR / Pool IQR |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: |")
        for kpi_name, kv in d["kpis"].items():
            lines.append(
                f"| `{kpi_name}` | {kv['train1_median']:.4f} | {kv['train2_median']:.4f} | "
                f"{kv['median_drift_tr2_minus_tr1']:+.4f} | {kv['train1_iqr']:.4f} | "
                f"{kv['train1_iqr_ratio_vs_pool']:.2f}x |"
            )
        lines.append("")

    g_test = summary["held_out_test_benchmark"]["global_preserved_model"]
    n_test = summary["held_out_test_benchmark"]["node_specific_model"]
    lines.extend([
        "## 4. Final Held-Out Test Set Benchmark (Evaluated Once After `train1+train2` Fit)",
        "",
        "| Model | Precision | Recall | F1-Score | FPR | PR-AUC (AP) | TP | FP | FN | TN |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| Global (Phase 2 Preserved) | {g_test['precision']:.4f} | {g_test['recall']:.4f} | "
        f"{g_test['f1_score']:.4f} | {g_test['false_positive_rate']*100:.2f}% | {g_test['average_precision']:.4f} | "
        f"{g_test['confusion_matrix']['tp']} | {g_test['confusion_matrix']['fp']} | "
        f"{g_test['confusion_matrix']['fn']} | {g_test['confusion_matrix']['tn']} |",
        f"| Node-Specific (Phase 2.1) | {n_test['precision']:.4f} | {n_test['recall']:.4f} | "
        f"{n_test['f1_score']:.4f} | {n_test['false_positive_rate']*100:.2f}% | {n_test['average_precision']:.4f} | "
        f"{n_test['confusion_matrix']['tp']} | {n_test['confusion_matrix']['fp']} | "
        f"{n_test['confusion_matrix']['fn']} | {n_test['confusion_matrix']['tn']} |",
        "",
        "### Held-Out Event Breakdown Comparison",
        "",
        "| Event | Rows | Global FPR / Recall | Node-Specific FPR / Recall |",
        "| :--- | ---: | ---: | ---: |",
    ])

    for ev in sorted(g_test["event_breakdown"].keys()):
        ge = g_test["event_breakdown"][ev]
        ne = n_test["event_breakdown"][ev]
        g_str = (
            f"Recall: {ge['recall']*100:.2f}% (TP={ge['true_positives']})"
            if "recall" in ge
            else f"FPR: {ge['false_positive_rate']*100:.2f}% (FP={ge['false_positives']})"
        )
        n_str = (
            f"Recall: {ne['recall']*100:.2f}% (TP={ne['true_positives']})"
            if "recall" in ne
            else f"FPR: {ne['false_positive_rate']*100:.2f}% (FP={ne['false_positives']})"
        )
        lines.append(f"| {ev} | {ge['total_rows']:,} | {g_str} | {n_str} |")

    lines.extend([
        "",
        "## 5. Recommendation",
        summary["recommendation_summary"],
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    ml_dir = _PROJECT_ROOT / "ml"
    raw_dir = ml_dir / "data" / "raw" / "AIClusterKPI"
    processed_dir = ml_dir / "data" / "processed" / "AIClusterKPI"
    preserved_global_path = ml_dir / "artifacts" / "anomaly" / "isolation_forest_pipeline.joblib"
    node_artifact_dir = ml_dir / "artifacts" / "anomaly" / "node_specific"
    reports_dir = ml_dir / "evaluation" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    datasets = _load_or_prepare_node_datasets(raw_dir=raw_dir, processed_dir=processed_dir)
    train1_node = datasets["train1_node"]
    train2_node = datasets["train2_node"]
    test_node = datasets["test_node"]
    groundtruth_df = datasets["groundtruth"]

    common_params = {
        "n_estimators": 200,
        "max_samples": 256,
        "contamination": 0.02,
        "random_state": 42,
        "max_gap_seconds": 180.0,
    }

    # --- Step A: Fair train1 -> train2 validation (Global vs Node-Specific) ---
    logger.info("Fitting Global and Node-Specific Isolation Forests on train1 only...")
    global_tr1 = IsolationForestDetector(**common_params).fit(train1_node, training_datasets=["train1"])
    node_tr1 = NodeSpecificIsolationForestDetector(**common_params).fit(
        train1_node, training_datasets=["train1"]
    )

    g_pred_tr1 = global_tr1.predict_df(train1_node, preserve_input_order=True)
    n_pred_tr1 = node_tr1.predict_df(train1_node, preserve_input_order=True)
    g_pred_tr2 = global_tr1.predict_df(train2_node, preserve_input_order=True)
    n_pred_tr2 = node_tr1.predict_df(train2_node, preserve_input_order=True)

    t1_table = _per_node_flag_table(train1_node, g_pred_tr1, n_pred_tr1)
    t2_table = _per_node_flag_table(train2_node, g_pred_tr2, n_pred_tr2)

    per_node_combined: Dict[str, Dict[str, Any]] = {}
    for node in sorted(t1_table.keys()):
        g1 = t1_table[node]["global_flag_rate"]
        g2 = t2_table[node]["global_flag_rate"]
        n1 = t1_table[node]["node_specific_flag_rate"]
        n2 = t2_table[node]["node_specific_flag_rate"]
        per_node_combined[node] = {
            "train1_rows": t1_table[node]["rows"],
            "train2_rows": t2_table[node]["rows"],
            "global_train1_rate": g1,
            "global_train2_rate": g2,
            "global_shift": round(g2 - g1, 6),
            "node_specific_train1_rate": n1,
            "node_specific_train2_rate": n2,
            "node_specific_shift": round(n2 - n1, 6),
        }

    aggregate_rates = {
        "train1_total_rows": int(len(train1_node)),
        "train2_total_rows": int(len(train2_node)),
        "global_train1_rate": round(float(g_pred_tr1["anomaly_flag"].mean()), 6),
        "global_train2_rate": round(float(g_pred_tr2["anomaly_flag"].mean()), 6),
        "global_shift": round(
            float(g_pred_tr2["anomaly_flag"].mean() - g_pred_tr1["anomaly_flag"].mean()), 6
        ),
        "node_specific_train1_rate": round(float(n_pred_tr1["anomaly_flag"].mean()), 6),
        "node_specific_train2_rate": round(float(n_pred_tr2["anomaly_flag"].mean()), 6),
        "node_specific_shift": round(
            float(n_pred_tr2["anomaly_flag"].mean() - n_pred_tr1["anomaly_flag"].mean()), 6
        ),
    }

    n3_n4_diag = _investigate_n3_n4_drift(
        train1_node=train1_node,
        train2_node=train2_node,
        global_preds_tr2=g_pred_tr2,
        node_preds_tr2=n_pred_tr2,
    )

    # --- Step B: Fit final Node-Specific ensemble on train1+train2 & save separate artifacts ---
    train_combined = pd.concat([train1_node, train2_node], ignore_index=True)
    logger.info("Fitting Node-Specific Isolation Forest on train1 + train2 and saving artifacts...")
    node_final = NodeSpecificIsolationForestDetector(
        **common_params,
        fallback_artifact_path=str(preserved_global_path),
    ).fit(train_combined, training_datasets=["train1", "train2"])
    saved_node_artifacts = node_final.save(artifact_dir=str(node_artifact_dir))

    # --- Step C: Final benchmark against preserved Phase 2 global artifact on held-out test ---
    global_preserved = IsolationForestDetector.load(str(preserved_global_path))
    node_loaded = NodeSpecificIsolationForestDetector.load(saved_node_artifacts["model_path"])

    test_aligned = AIClusterKPIAdapter.align_groundtruth_node_level(test_node, groundtruth_df)
    y_true = test_aligned["gt_is_anomaly"].to_numpy(dtype=np.int32)
    events = test_aligned["gt_event"]

    g_test_preds = global_preserved.predict_df(test_aligned, preserve_input_order=True)
    n_test_preds = node_loaded.predict_df(test_aligned, preserve_input_order=True)

    g_test_metrics = evaluate_anomaly_predictions(
        y_true=y_true,
        y_pred=g_test_preds["anomaly_flag"].to_numpy(dtype=np.int32),
        anomaly_scores=g_test_preds["anomaly_score"].to_numpy(dtype=np.float32),
        events=events,
    )
    n_test_metrics = evaluate_anomaly_predictions(
        y_true=y_true,
        y_pred=n_test_preds["anomaly_flag"].to_numpy(dtype=np.int32),
        anomaly_scores=n_test_preds["anomaly_score"].to_numpy(dtype=np.float32),
        events=events,
    )

    # Determine data-driven recommendation from train1->train2 stability and held-out benchmark
    n_shift_abs = abs(aggregate_rates["node_specific_shift"])
    g_shift_abs = abs(aggregate_rates["global_shift"])
    if (
        n_test_metrics["f1_score"] > g_test_metrics["f1_score"]
        and n_test_metrics["false_positive_rate"] <= g_test_metrics["false_positive_rate"] + 0.01
        and n_shift_abs <= g_shift_abs + 0.05
    ):
        rec = (
            "**Adopt node-specific models with global fallback**, OR investigate multi-week baseline drift mitigation: "
            "node-specific scoring improved held-out anomaly detection while keeping the global Phase 2 model as fallback."
        )
    elif n_shift_abs > g_shift_abs * 1.5 and n_test_metrics["false_positive_rate"] > 0.05:
        rec = (
            "**Retain the global Isolation Forest for now and investigate further**: "
            "per-node `RobustScaler` + `IsolationForest` is sensitive to multi-week node baseline drift "
            f"(aggregate `train1->train2` flag rate jumped from {aggregate_rates['node_specific_train1_rate']*100:.2f}% "
            f"to {aggregate_rates['node_specific_train2_rate']*100:.2f}%), causing excessive false positives on held-out test data."
        )
    else:
        rec = (
            "**Investigate further (neither pure global nor pure unadjusted per-node is deployment-ready)**: "
            f"Global `train1->train2` shift={aggregate_rates['global_shift']*100:+.2f}% "
            f"(Test F1={g_test_metrics['f1_score']:.4f}, FPR={g_test_metrics['false_positive_rate']*100:.2f}%); "
            f"Node-specific `train1->train2` shift={aggregate_rates['node_specific_shift']*100:+.2f}% "
            f"(Test F1={n_test_metrics['f1_score']:.4f}, FPR={n_test_metrics['false_positive_rate']*100:.2f}%)."
        )

    summary: Dict[str, Any] = {
        "train1_to_train2_comparison": {
            "per_node_table": per_node_combined,
            "aggregate": aggregate_rates,
        },
        "n3_n4_investigation": n3_n4_diag,
        "saved_node_specific_artifacts": saved_node_artifacts,
        "preserved_global_artifact": str(preserved_global_path),
        "held_out_test_benchmark": {
            "global_preserved_model": g_test_metrics,
            "node_specific_model": n_test_metrics,
        },
        "recommendation_summary": rec,
    }

    json_path = reports_dir / "global_vs_node_iforest_comparison.json"
    md_path = reports_dir / "global_vs_node_iforest_comparison.md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(_build_markdown_report(summary))

    logger.info("Comparison reports saved: %s | %s", json_path, md_path)
    logger.info(
        "train1->train2 aggregate: Global %.2f%% -> %.2f%% | Node-Specific %.2f%% -> %.2f%%",
        aggregate_rates["global_train1_rate"] * 100.0,
        aggregate_rates["global_train2_rate"] * 100.0,
        aggregate_rates["node_specific_train1_rate"] * 100.0,
        aggregate_rates["node_specific_train2_rate"] * 100.0,
    )
    logger.info(
        "Held-out test: Global F1=%.4f (PR-AUC=%.4f, FPR=%.2f%%) | Node-Specific F1=%.4f (PR-AUC=%.4f, FPR=%.2f%%)",
        g_test_metrics["f1_score"],
        g_test_metrics["average_precision"],
        g_test_metrics["false_positive_rate"] * 100.0,
        n_test_metrics["f1_score"],
        n_test_metrics["average_precision"],
        n_test_metrics["false_positive_rate"] * 100.0,
    )


if __name__ == "__main__":
    main()

