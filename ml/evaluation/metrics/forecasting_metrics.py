"""Forecasting Evaluation Metrics, Persistence Comparison, Plots, and Reporting (Phase 3)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> Dict[str, float]:
    """Compute standard regression metrics (MAE, RMSE, R2) for numeric targets."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    mae = float(mean_absolute_error(yt, yp))
    rmse = float(np.sqrt(mean_squared_error(yt, yp)))
    r2 = float(r2_score(yt, yp))
    return {
        "n_samples": int(len(yt)),
        "target_mean": round(float(np.mean(yt)), 6),
        "target_std": round(float(np.std(yt)), 6),
        "mae": round(mae, 6),
        "rmse": round(rmse, 6),
        "r2": round(r2, 6),
    }


def evaluate_against_persistence(
    y_true: np.ndarray,
    y_pred_rf: np.ndarray,
    y_pred_persistence: np.ndarray,
    target_label: str,
    unit: str,
) -> Dict[str, Any]:
    """Evaluate Random Forest predictions against persistence baseline y_hat(t+H) = y(t)."""
    rf_m = compute_regression_metrics(y_true, y_pred_rf)
    base_m = compute_regression_metrics(y_true, y_pred_persistence)

    mae_diff = base_m["mae"] - rf_m["mae"]
    rmse_diff = base_m["rmse"] - rf_m["rmse"]
    r2_diff = rf_m["r2"] - base_m["r2"]

    mae_pct = (mae_diff / base_m["mae"] * 100.0) if base_m["mae"] > 0 else 0.0
    rmse_pct = (rmse_diff / base_m["rmse"] * 100.0) if base_m["rmse"] > 0 else 0.0

    return {
        "target": target_label,
        "unit": unit,
        "persistence_baseline": base_m,
        "random_forest": rf_m,
        "comparison": {
            "mae_improvement": round(mae_diff, 6),
            "mae_improvement_pct": round(mae_pct, 2),
            "rmse_improvement": round(rmse_diff, 6),
            "rmse_improvement_pct": round(rmse_pct, 2),
            "r2_gain": round(r2_diff, 6),
            "rf_beats_persistence_mae": bool(rf_m["mae"] < base_m["mae"]),
            "rf_beats_persistence_rmse": bool(rf_m["rmse"] < base_m["rmse"]),
            "rf_beats_persistence_r2": bool(rf_m["r2"] > base_m["r2"]),
        },
    }


def _plot_actual_vs_predicted(
    y_true: np.ndarray,
    y_pred_rf: np.ndarray,
    y_pred_base: np.ndarray,
    title: str,
    unit_label: str,
    out_path: str,
) -> None:
    """Plot Actual vs Predicted scatter (with y=x reference) + sample chronological trace."""
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    # Left: Scatter plot
    ax0 = axes[0]
    n = len(y_true)
    if n > 4000:
        idx = np.linspace(0, n - 1, 4000, dtype=int)
        yt_s, yp_s = y_true[idx], y_pred_rf[idx]
    else:
        yt_s, yp_s = y_true, y_pred_rf

    ax0.scatter(yt_s, yp_s, alpha=0.25, s=10, color="#1565C0", label="Random Forest Predictions")
    lo = float(min(np.min(yt_s), np.min(yp_s)))
    hi = float(max(np.max(yt_s), np.max(yp_s)))
    ax0.plot([lo, hi], [lo, hi], "r--", lw=1.5, label="Ideal (Actual = Predicted)")
    ax0.set_xlabel(f"Actual Measured ({unit_label})")
    ax0.set_ylabel(f"Predicted 15m Ahead ({unit_label})")
    ax0.set_title(f"{title} — Actual vs Predicted")
    ax0.grid(True, alpha=0.3)
    ax0.legend(loc="upper left")

    # Right: Sample sequential test slice (up to 400 points)
    ax1 = axes[1]
    trace_n = min(400, n)
    xs = np.arange(trace_n)
    ax1.plot(xs, y_true[:trace_n], color="#2E7D32", lw=1.5, label="Actual Measured")
    ax1.plot(xs, y_pred_rf[:trace_n], color="#1565C0", lw=1.3, alpha=0.9, label="RF Predicted")
    ax1.plot(xs, y_pred_base[:trace_n], color="#9E9E9E", lw=1.0, linestyle=":", label="Persistence Baseline")
    ax1.set_xlabel("Test Sample Index (Chronological)")
    ax1.set_ylabel(unit_label)
    ax1.set_title(f"{title} — Held-Out Test Trace (First {trace_n} Samples)")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="upper right")

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def save_forecasting_plots(
    cpu_true: np.ndarray,
    cpu_rf: np.ndarray,
    cpu_base: np.ndarray,
    ram_true: np.ndarray,
    ram_rf: np.ndarray,
    ram_base: np.ndarray,
    cpu_eval: Dict[str, Any],
    ram_eval: Dict[str, Any],
    plots_dir: str = r"ml\evaluation\plots",
) -> Dict[str, str]:
    """Generate and save all 4 Phase 3 forecasting evaluation plots."""
    os.makedirs(plots_dir, exist_ok=True)
    saved: Dict[str, str] = {}

    cpu_path = os.path.join(plots_dir, "cpu_actual_vs_predicted.png")
    _plot_actual_vs_predicted(
        cpu_true, cpu_rf, cpu_base, "CPU Utilization (15-min Horizon)", "%", cpu_path
    )
    saved["cpu_actual_vs_predicted"] = cpu_path

    ram_path = os.path.join(plots_dir, "ram_actual_vs_predicted.png")
    _plot_actual_vs_predicted(
        ram_true, ram_rf, ram_base, "RAM Usage (15-min Horizon)", "GiB", ram_path
    )
    saved["ram_actual_vs_predicted"] = ram_path

    # 3. Residual diagnostics
    res_cpu = cpu_true - cpu_rf
    res_ram = ram_true - ram_rf
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))

    axes[0, 0].hist(res_cpu, bins=50, color="#1565C0", alpha=0.8)
    axes[0, 0].axvline(0.0, color="#C62828", linestyle="--", lw=1.2)
    axes[0, 0].set_title("CPU Residual Distribution (Actual - Predicted)")
    axes[0, 0].set_xlabel("Error (%)")
    axes[0, 0].set_ylabel("Count")
    axes[0, 0].grid(True, alpha=0.3)

    step_c = max(1, len(cpu_rf) // 3000)
    axes[0, 1].scatter(cpu_rf[::step_c], res_cpu[::step_c], alpha=0.25, s=8, color="#1565C0")
    axes[0, 1].axhline(0.0, color="#C62828", linestyle="--", lw=1.2)
    axes[0, 1].set_title("CPU Residuals vs Predicted")
    axes[0, 1].set_xlabel("Predicted CPU (%)")
    axes[0, 1].set_ylabel("Residual (%)")
    axes[0, 1].grid(True, alpha=0.3)

    axes[1, 0].hist(res_ram, bins=50, color="#2E7D32", alpha=0.8)
    axes[1, 0].axvline(0.0, color="#C62828", linestyle="--", lw=1.2)
    axes[1, 0].set_title("RAM Residual Distribution (Actual - Predicted)")
    axes[1, 0].set_xlabel("Error (GiB)")
    axes[1, 0].set_ylabel("Count")
    axes[1, 0].grid(True, alpha=0.3)

    step_r = max(1, len(ram_rf) // 3000)
    axes[1, 1].scatter(ram_rf[::step_r], res_ram[::step_r], alpha=0.25, s=8, color="#2E7D32")
    axes[1, 1].axhline(0.0, color="#C62828", linestyle="--", lw=1.2)
    axes[1, 1].set_title("RAM Residuals vs Predicted")
    axes[1, 1].set_xlabel("Predicted RAM (GiB)")
    axes[1, 1].set_ylabel("Residual (GiB)")
    axes[1, 1].grid(True, alpha=0.3)

    fig.tight_layout()
    res_path = os.path.join(plots_dir, "forecasting_residuals.png")
    fig.savefig(res_path, dpi=150)
    plt.close(fig)
    saved["forecasting_residuals"] = res_path

    # 4. Baseline vs Random Forest comparison bar chart
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    metrics_labels = ["MAE", "RMSE"]

    cpu_base_vals = [cpu_eval["persistence_baseline"]["mae"], cpu_eval["persistence_baseline"]["rmse"]]
    cpu_rf_vals = [cpu_eval["random_forest"]["mae"], cpu_eval["random_forest"]["rmse"]]
    x = np.arange(len(metrics_labels))
    w = 0.35
    axes[0].bar(x - w / 2, cpu_base_vals, w, label="Persistence Baseline", color="#9E9E9E")
    axes[0].bar(x + w / 2, cpu_rf_vals, w, label="Random Forest", color="#1565C0")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(metrics_labels)
    axes[0].set_ylabel("Error (%)")
    axes[0].set_title("CPU Forecast Error (Held-Out Test)")
    axes[0].legend()
    axes[0].grid(True, axis="y", alpha=0.3)

    ram_base_vals = [ram_eval["persistence_baseline"]["mae"], ram_eval["persistence_baseline"]["rmse"]]
    ram_rf_vals = [ram_eval["random_forest"]["mae"], ram_eval["random_forest"]["rmse"]]
    axes[1].bar(x - w / 2, ram_base_vals, w, label="Persistence Baseline", color="#9E9E9E")
    axes[1].bar(x + w / 2, ram_rf_vals, w, label="Random Forest", color="#2E7D32")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(metrics_labels)
    axes[1].set_ylabel("Error (GiB)")
    axes[1].set_title("RAM Forecast Error (Held-Out Test)")
    axes[1].legend()
    axes[1].grid(True, axis="y", alpha=0.3)

    fig.tight_layout()
    cmp_path = os.path.join(plots_dir, "baseline_vs_rf_comparison.png")
    fig.savefig(cmp_path, dpi=150)
    plt.close(fig)
    saved["baseline_vs_rf_comparison"] = cmp_path

    return saved


def save_forecasting_report(
    report_payload: Dict[str, Any],
    reports_dir: str = r"ml\evaluation\reports",
) -> Dict[str, str]:
    """Save JSON and Markdown evaluation reports for Phase 3 forecasting."""
    os.makedirs(reports_dir, exist_ok=True)
    json_path = os.path.join(reports_dir, "forecasting_evaluation_report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, indent=2)

    cpu_test = report_payload["test_evaluation"]["cpu"]
    ram_test = report_payload["test_evaluation"]["ram"]
    cpu_val = report_payload["validation_evaluation"]["cpu"]
    ram_val = report_payload["validation_evaluation"]["ram"]

    lines: List[str] = [
        "# GreenOps Phase 3 — CPU & RAM Resource Forecasting Report",
        "",
        "## 1. Dataset & Horizon Summary",
        f"- **Dataset**: CODEF (`{report_payload['dataset_summary']['unique_paired_runs']}` unique paired runs, "
        f"`{report_payload['dataset_summary']['dedup_excluded_runs']}` duplicate `dynamic_joinbyfield` runs excluded)",
        f"- **Observed Sampling Intervals**: `{report_payload['dataset_summary']['sampling_intervals_sec']}` seconds",
        "- **Target Horizon**: **15 minutes (`900` seconds)** ahead "
        "(`180` samples at `5.0s`, `30` samples at `30.0s`, verified via timestamp deltas per run)",
        "",
        "## 2. Held-Out Test Set Results (Random Forest vs Persistence Baseline)",
        "",
        "| Target | Split | Model | MAE | RMSE | R² | Improvement vs Persistence (MAE / RMSE) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | :--- |",
    ]

    for target_name, val_d, test_d in [
        ("CPU (%)", cpu_val, cpu_test),
        ("RAM (GiB)", ram_val, ram_test),
    ]:
        for split_label, d in [("Validation", val_d), ("Test", test_d)]:
            b = d["persistence_baseline"]
            r = d["random_forest"]
            c = d["comparison"]
            lines.append(
                f"| {target_name} | {split_label} | Persistence Baseline | "
                f"{b['mae']:.4f} | {b['rmse']:.4f} | {b['r2']:.4f} | — |"
            )
            lines.append(
                f"| {target_name} | {split_label} | Random Forest | "
                f"{r['mae']:.4f} | {r['rmse']:.4f} | {r['r2']:.4f} | "
                f"{c['mae_improvement']:+.4f} ({c['mae_improvement_pct']:+.2f}%) / "
                f"{c['rmse_improvement']:+.4f} ({c['rmse_improvement_pct']:+.2f}%) |"
            )

    md_path = os.path.join(reports_dir, "forecasting_evaluation_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return {"json_report": json_path, "md_report": md_path}

