"""
Anomaly Detection Evaluation Metrics and Reporting for GreenOps ML Module.
Computes classification metrics, confusion matrix, FPR, PR-AUC, per-event
benign false positive breakdowns, and saves diagnostic plots.
"""

import os
import json
from typing import Any, Dict, Optional
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import (
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    precision_recall_curve,
    average_precision_score,
)


def evaluate_anomaly_predictions(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    anomaly_scores: np.ndarray,
    events: Optional[pd.Series] = None,
) -> Dict[str, Any]:
    """
    Evaluates binary anomaly predictions and continuous anomaly scores
    against aligned node-level ground-truth labels.
    """
    y_true = np.asarray(y_true, dtype=int)
    y_pred = np.asarray(y_pred, dtype=int)
    anomaly_scores = np.asarray(anomaly_scores, dtype=float)

    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = float(precision_score(y_true, y_pred, zero_division=0))
    recall = float(recall_score(y_true, y_pred, zero_division=0))
    f1 = float(f1_score(y_true, y_pred, zero_division=0))
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    ap = float(average_precision_score(y_true, anomaly_scores)) if len(np.unique(y_true)) > 1 else 0.0
    baseline_positive_rate = float(np.mean(y_true))

    metrics: Dict[str, Any] = {
        "total_observations": int(len(y_true)),
        "total_positive_anomalies": int(np.sum(y_true == 1)),
        "total_negative_normal": int(np.sum(y_true == 0)),
        "baseline_positive_rate": round(baseline_positive_rate, 6),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1_score": round(f1, 6),
        "false_positive_rate": round(fpr, 6),
        "average_precision": round(ap, 6),
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }

    # Per-event breakdown (especially investigating benign events vs true fault events)
    if events is not None:
        df_eval = pd.DataFrame({
            "y_true": y_true,
            "y_pred": y_pred,
            "score": anomaly_scores,
            "event": pd.Series(events).astype(str).values,
        })
        event_breakdown = {}
        for ev, grp in df_eval.groupby("event"):
            n_total = int(len(grp))
            n_true_pos = int((grp["y_true"] == 1).sum())
            n_true_neg = int((grp["y_true"] == 0).sum())
            n_flagged = int((grp["y_pred"] == 1).sum())
            n_fp = int(((grp["y_true"] == 0) & (grp["y_pred"] == 1)).sum())
            n_tp = int(((grp["y_true"] == 1) & (grp["y_pred"] == 1)).sum())

            ev_info = {
                "total_rows": n_total,
                "true_anomalies": n_true_pos,
                "true_normals": n_true_neg,
                "predicted_anomalies": n_flagged,
                "false_positives": n_fp,
                "true_positives": n_tp,
                "mean_anomaly_score": round(float(grp["score"].mean()), 6),
            }
            if n_true_neg > 0:
                ev_info["false_positive_rate"] = round(float(n_fp / n_true_neg), 6)
            if n_true_pos > 0:
                ev_info["recall"] = round(float(n_tp / n_true_pos), 6)

            event_breakdown[str(ev)] = ev_info
        metrics["event_breakdown"] = event_breakdown

    return metrics


def save_evaluation_plots(
    y_true: np.ndarray,
    anomaly_scores: np.ndarray,
    events: Optional[pd.Series] = None,
    plots_dir: str = r"ml\evaluation\plots",
) -> Dict[str, str]:
    """Generates and saves Precision-Recall curve and score distribution plots."""
    os.makedirs(plots_dir, exist_ok=True)
    saved = {}

    # 1. Precision-Recall Curve
    prec, rec, _ = precision_recall_curve(y_true, anomaly_scores)
    ap = average_precision_score(y_true, anomaly_scores)
    baseline = np.mean(y_true)

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.plot(rec, prec, color="#2E7D32", lw=2, label=f"Isolation Forest (AP = {ap:.4f})")
    ax.axhline(baseline, color="#757575", linestyle="--", lw=1.2, label=f"No-Skill Baseline ({baseline:.4f})")
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("GreenOps Isolation Forest — Precision-Recall Curve (Held-out Test)")
    ax.set_xlim([0.0, 1.0])
    ax.set_ylim([0.0, 1.05])
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right")
    pr_path = os.path.join(plots_dir, "anomaly_pr_curve.png")
    fig.tight_layout()
    fig.savefig(pr_path, dpi=150)
    plt.close(fig)
    saved["pr_curve"] = pr_path

    # 2. Anomaly score distribution across GT events
    if events is not None:
        df_plot = pd.DataFrame({"score": anomaly_scores, "event": pd.Series(events).astype(str).values})
        order = sorted(df_plot["event"].unique())
        data = [df_plot[df_plot["event"] == ev]["score"].values for ev in order]

        fig, ax = plt.subplots(figsize=(9, 5))
        ax.boxplot(data, tick_labels=order, showfliers=False)
        ax.axhline(0.0, color="#C62828", linestyle="--", lw=1.2, label="Decision Boundary (0.0)")
        ax.set_ylabel("Anomaly Score (-decision_function)")
        ax.set_title("Anomaly Score Distribution by Ground-Truth Event")
        ax.tick_params(axis="x", rotation=20)
        ax.grid(True, axis="y", alpha=0.3)
        ax.legend(loc="upper right")
        dist_path = os.path.join(plots_dir, "anomaly_score_by_event.png")
        fig.tight_layout()
        fig.savefig(dist_path, dpi=150)
        plt.close(fig)
        saved["score_by_event"] = dist_path

    return saved


def save_evaluation_report(
    metrics: Dict[str, Any],
    validation_summary: Dict[str, Any],
    reports_dir: str = r"ml\evaluation\reports",
) -> Dict[str, str]:
    """Writes JSON and human-readable Markdown evaluation reports."""
    os.makedirs(reports_dir, exist_ok=True)
    full_report = {
        "validation_train_only": validation_summary,
        "held_out_test_evaluation": metrics,
    }

    json_path = os.path.join(reports_dir, "anomaly_evaluation_report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)

    cm = metrics["confusion_matrix"]
    md_lines = [
        "# GreenOps Isolation Forest Anomaly Detection — Evaluation Report",
        "",
        "## 1. Held-Out Test Set Metrics (Node-Level Ground Truth Aligned)",
        f"- **Total Node-Timestamp Observations**: {metrics['total_observations']:,}",
        f"- **True Anomalies**: {metrics['total_positive_anomalies']:,} ({metrics['baseline_positive_rate']*100:.2f}%)",
        f"- **True Normals (incl. Benign Events)**: {metrics['total_negative_normal']:,}",
        f"- **Precision**: {metrics['precision']:.4f}",
        f"- **Recall**: {metrics['recall']:.4f}",
        f"- **F1-Score**: {metrics['f1_score']:.4f}",
        f"- **False Positive Rate (FPR)**: {metrics['false_positive_rate']*100:.2f}%",
        f"- **Average Precision (PR-AUC)**: {metrics['average_precision']:.4f}",
        "",
        "### Confusion Matrix",
        f"- True Negatives (TN): **{cm['tn']:,}**",
        f"- False Positives (FP): **{cm['fp']:,}**",
        f"- False Negatives (FN): **{cm['fn']:,}**",
        f"- True Positives (TP): **{cm['tp']:,}**",
        "",
    ]

    if "event_breakdown" in metrics:
        md_lines.extend([
            "## 2. Breakdown by Event Type (Benign vs Fault Events)",
            "",
            "| Event | Rows | True Anom | Flagged | FP | TP | FPR / Recall | Mean Score |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for ev, info in sorted(metrics["event_breakdown"].items()):
            rate_str = (
                f"Recall: {info['recall']*100:.2f}%"
                if "recall" in info
                else f"FPR: {info.get('false_positive_rate', 0)*100:.2f}%"
            )
            md_lines.append(
                f"| {ev} | {info['total_rows']:,} | {info['true_anomalies']:,} | "
                f"{info['predicted_anomalies']:,} | {info['false_positives']:,} | "
                f"{info['true_positives']:,} | {rate_str} | {info['mean_anomaly_score']:.4f} |"
            )

    md_path = os.path.join(reports_dir, "anomaly_evaluation_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    return {"json_report": json_path, "md_report": md_path}

