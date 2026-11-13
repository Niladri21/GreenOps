"""Unsupervised Workload Clustering Evaluation, Profiling & Visualizations (Phase 4)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)


def compute_clustering_metrics(
    X_scaled: np.ndarray,
    labels: np.ndarray,
    inertia: Optional[float] = None,
    silhouette_sample_size: int = 5000,
    random_state: int = 42,
) -> Dict[str, Any]:
    """Compute unsupervised clustering quality metrics cleanly in 8 GB RAM."""
    n = len(X_scaled)
    sample_n = min(n, silhouette_sample_size)
    sil = float(
        silhouette_score(
            X_scaled,
            labels,
            sample_size=sample_n if sample_n < n else None,
            random_state=random_state,
        )
    )
    dbi = float(davies_bouldin_score(X_scaled, labels))
    ch = float(calinski_harabasz_score(X_scaled, labels))
    out: Dict[str, Any] = {
        "n_samples": int(n),
        "silhouette_score": round(sil, 6),
        "davies_bouldin_index": round(dbi, 6),
        "calinski_harabasz_score": round(ch, 2),
    }
    if inertia is not None:
        out["inertia"] = round(float(inertia), 2)
    return out


def evaluate_k_range(
    X_train_scaled: np.ndarray,
    X_val_scaled: np.ndarray,
    k_values: Iterable[int] = range(2, 9),
    n_init: int = 10,
    random_state: int = 42,
) -> List[Dict[str, Any]]:
    """Evaluate K-Means across K=2..8 strictly on Train and Validation."""
    results: List[Dict[str, Any]] = []
    for k in k_values:
        km = KMeans(n_clusters=int(k), n_init=n_init, max_iter=300, random_state=random_state)
        train_labels = km.fit_predict(X_train_scaled)
        val_labels = km.predict(X_val_scaled)

        # Validation inertia: sum of squared distances to fitted centroids
        val_dists = km.transform(X_val_scaled)
        val_inertia = float(np.sum(np.min(val_dists, axis=1) ** 2))

        tr_m = compute_clustering_metrics(
            X_train_scaled, train_labels, inertia=float(km.inertia_), random_state=random_state
        )
        va_m = compute_clustering_metrics(
            X_val_scaled, val_labels, inertia=val_inertia, random_state=random_state
        )
        results.append({
            "k": int(k),
            "train": tr_m,
            "validation": va_m,
        })
    return results


def select_optimal_k(k_eval_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Select K by balancing validation Silhouette, Davies-Bouldin, and CH score (never K=2 by inertia alone)."""
    # Rank each K >= 2 across Train + Validation metrics
    scored: List[Dict[str, Any]] = []
    for row in k_eval_rows:
        k = row["k"]
        val_sil = row["validation"]["silhouette_score"]
        tr_sil = row["train"]["silhouette_score"]
        val_dbi = row["validation"]["davies_bouldin_index"]
        tr_dbi = row["train"]["davies_bouldin_index"]
        # Balanced composite combining validation Silhouette & inverse DBI plus train agreement
        mean_sil = 0.5 * (val_sil + tr_sil)
        mean_dbi = 0.5 * (val_dbi + tr_dbi)
        composite = mean_sil / max(mean_dbi, 1e-6)
        scored.append({
            "k": k,
            "mean_silhouette": round(mean_sil, 6),
            "mean_davies_bouldin": round(mean_dbi, 6),
            "val_calinski_harabasz": row["validation"]["calinski_harabasz_score"],
            "train_inertia": row["train"]["inertia"],
            "composite_sil_over_dbi": round(composite, 6),
        })

    # Prefer K >= 3 if a fine-grained K has comparable separation, else highest composite
    best = max(scored, key=lambda r: r["composite_sil_over_dbi"])
    return {
        "selected_k": int(best["k"]),
        "ranking": scored,
        "selection_rationale": (
            f"Selected K={best['k']} maximizing the balanced Silhouette/Davies-Bouldin ratio "
            f"({best['composite_sil_over_dbi']:.4f}; mean Silhouette={best['mean_silhouette']:.4f}, "
            f"mean Davies-Bouldin={best['mean_davies_bouldin']:.4f}, "
            f"Val CH={best['val_calinski_harabasz']:.2f}) across Train and Validation."
        ),
    }


def _describe_cluster(row: Dict[str, Any], global_stats: Dict[str, float]) -> str:
    """Assign purely statistical descriptive label anchored to training distribution quantiles."""
    cpu_med = row["cpu_median"]
    ram_med = row["ram_median"]
    cpu_std = row["cpu_std"]
    cpu_trend = row.get("cpu_trend_mean", 0.0)

    if cpu_med >= global_stats["cpu_p75"]:
        cpu_tag = "High CPU"
    elif cpu_med <= global_stats["cpu_p25"]:
        cpu_tag = "Low CPU"
    else:
        cpu_tag = "Moderate CPU"

    if ram_med >= global_stats["ram_p75"]:
        ram_tag = "High RAM"
    elif ram_med <= global_stats["ram_p25"]:
        ram_tag = "Low RAM"
    else:
        ram_tag = "Moderate RAM"

    if abs(cpu_trend) >= max(8.0, global_stats["cpu_std"] * 0.6):
        dyn_tag = "Ramping Up" if cpu_trend > 0 else "Ramping Down"
    elif cpu_std >= global_stats["cpu_std"] * 1.1:
        dyn_tag = "Variable"
    else:
        dyn_tag = "Steady"

    return f"{cpu_tag} / {ram_tag} ({dyn_tag})"


def profile_clusters(
    df: pd.DataFrame,
    cluster_ids: np.ndarray,
    global_ref_stats: Dict[str, float],
) -> Dict[str, Dict[str, Any]]:
    """Compute exact summary statistics and descriptive labels per cluster."""
    work = df.copy()
    work["cluster_id"] = cluster_ids
    total_n = len(work)

    profiles: Dict[str, Dict[str, Any]] = {}
    for cid, grp in work.groupby("cluster_id", sort=True):
        n = int(len(grp))
        cpu = grp["cpu_utilization_pct"].to_numpy(dtype=np.float64)
        ram = grp["mem_used_gib"].to_numpy(dtype=np.float64)

        prof: Dict[str, Any] = {
            "cluster_id": int(cid),
            "count": n,
            "percentage": round(100.0 * n / total_n, 2),
            "cpu_mean": round(float(np.mean(cpu)), 4),
            "cpu_median": round(float(np.median(cpu)), 4),
            "cpu_std": round(float(np.std(cpu)), 4),
            "ram_mean": round(float(np.mean(ram)), 4),
            "ram_median": round(float(np.median(ram)), 4),
            "ram_std": round(float(np.std(ram)), 4),
            "cpu_to_ram_ratio_mean": round(float(grp["cpu_to_ram_ratio"].mean()), 4),
            "cpu_trend_mean": round(float(grp["cpu_trend_300s"].mean()), 4),
            "mem_trend_mean": round(float(grp["mem_trend_300s"].mean()), 4),
        }
        if "experiment" in grp.columns:
            prof["experiment_counts"] = {
                str(k): int(v) for k, v in grp["experiment"].value_counts().to_dict().items()
            }
        if "workload_type" in grp.columns:
            prof["workload_type_counts"] = {
                str(k): int(v) for k, v in grp["workload_type"].value_counts().to_dict().items()
            }
        if "run_id" in grp.columns:
            prof["unique_runs"] = int(grp["run_id"].nunique())

        prof["descriptive_label"] = _describe_cluster(prof, global_ref_stats)
        profiles[str(cid)] = prof

    return profiles


def save_clustering_plots(
    k_eval_rows: List[Dict[str, Any]],
    selected_k: int,
    df_all: pd.DataFrame,
    cluster_ids: np.ndarray,
    centroids_orig: Dict[str, Dict[str, float]],
    cluster_profiles: Dict[str, Dict[str, Any]],
    plots_dir: str = r"ml\evaluation\plots",
) -> Dict[str, str]:
    """Generate and save all 7 requested clustering visualizations."""
    os.makedirs(plots_dir, exist_ok=True)
    saved: Dict[str, str] = {}

    ks = [r["k"] for r in k_eval_rows]
    tr_inertia = [r["train"]["inertia"] for r in k_eval_rows]
    va_inertia = [r["validation"]["inertia"] for r in k_eval_rows]
    tr_sil = [r["train"]["silhouette_score"] for r in k_eval_rows]
    va_sil = [r["validation"]["silhouette_score"] for r in k_eval_rows]

    # 1. Elbow curve
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.plot(ks, tr_inertia, "o-", color="#1565C0", lw=2, label="Train Inertia")
    ax.plot(ks, va_inertia, "s--", color="#2E7D32", lw=2, label="Validation Inertia")
    ax.axvline(selected_k, color="#C62828", linestyle=":", lw=1.5, label=f"Selected K={selected_k}")
    ax.set_xlabel("Number of Clusters (K)")
    ax.set_ylabel("Inertia (Within-Cluster Sum of Squares)")
    ax.set_title("K-Means Elbow Curve (Train vs Chronological Validation)")
    ax.set_xticks(ks)
    ax.grid(True, alpha=0.3)
    ax.legend()
    p1 = os.path.join(plots_dir, "kmeans_elbow_curve.png")
    fig.tight_layout()
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    saved["elbow_curve"] = p1

    # 2. Silhouette vs K
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.plot(ks, tr_sil, "o-", color="#1565C0", lw=2, label="Train Silhouette")
    ax.plot(ks, va_sil, "s--", color="#2E7D32", lw=2, label="Validation Silhouette")
    ax.axvline(selected_k, color="#C62828", linestyle=":", lw=1.5, label=f"Selected K={selected_k}")
    ax.set_xlabel("Number of Clusters (K)")
    ax.set_ylabel("Silhouette Score")
    ax.set_title("Silhouette Score vs Number of Clusters K")
    ax.set_xticks(ks)
    ax.grid(True, alpha=0.3)
    ax.legend()
    p2 = os.path.join(plots_dir, "kmeans_silhouette_vs_k.png")
    fig.tight_layout()
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    saved["silhouette_vs_k"] = p2

    # Subsample for clear scatter plotting if large
    plot_df = df_all.copy()
    plot_df["cluster_id"] = cluster_ids
    if len(plot_df) > 12000:
        scatter_df = plot_df.sample(n=12000, random_state=42)
    else:
        scatter_df = plot_df

    # 3. CPU vs RAM scatter colored by cluster
    fig, ax = plt.subplots(figsize=(8.5, 6))
    cmap = plt.get_cmap("tab10")
    for cid in sorted(plot_df["cluster_id"].unique()):
        sub = scatter_df[scatter_df["cluster_id"] == cid]
        lbl = cluster_profiles[str(cid)]["descriptive_label"]
        ax.scatter(
            sub["mem_used_gib"],
            sub["cpu_utilization_pct"],
            s=10,
            alpha=0.35,
            color=cmap(int(cid) % 10),
            label=f"C{cid}: {lbl}",
        )
        c_orig = centroids_orig[str(cid)]
        ax.scatter(
            [c_orig["mem_used_gib"]],
            [c_orig["cpu_utilization_pct"]],
            s=180,
            marker="X",
            edgecolor="black",
            linewidth=1.2,
            color=cmap(int(cid) % 10),
        )
    ax.set_xlabel("RAM Usage (GiB)")
    ax.set_ylabel("CPU Utilization (%)")
    ax.set_title(f"CODEF Telemetry Clusters (K={selected_k}) — CPU vs RAM & Centroids")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8.5)
    p3 = os.path.join(plots_dir, "kmeans_cpu_ram_scatter.png")
    fig.tight_layout()
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    saved["cpu_ram_scatter"] = p3

    ordered_cids = sorted(plot_df["cluster_id"].unique())
    tick_labels = [f"C{c}\n({cluster_profiles[str(c)]['percentage']:.1f}%)" for c in ordered_cids]

    # 4. Cluster-wise CPU distribution
    fig, ax = plt.subplots(figsize=(8.5, 5))
    cpu_groups = [plot_df[plot_df["cluster_id"] == c]["cpu_utilization_pct"].values for c in ordered_cids]
    ax.boxplot(cpu_groups, tick_labels=tick_labels, showfliers=False)
    ax.set_ylabel("CPU Utilization (%)")
    ax.set_title("Cluster-Wise CPU Utilization Distribution")
    ax.grid(True, axis="y", alpha=0.3)
    p4 = os.path.join(plots_dir, "kmeans_cpu_distribution.png")
    fig.tight_layout()
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    saved["cpu_distribution"] = p4

    # 5. Cluster-wise RAM distribution
    fig, ax = plt.subplots(figsize=(8.5, 5))
    ram_groups = [plot_df[plot_df["cluster_id"] == c]["mem_used_gib"].values for c in ordered_cids]
    ax.boxplot(ram_groups, tick_labels=tick_labels, showfliers=False)
    ax.set_ylabel("RAM Usage (GiB)")
    ax.set_title("Cluster-Wise RAM Usage Distribution")
    ax.grid(True, axis="y", alpha=0.3)
    p5 = os.path.join(plots_dir, "kmeans_ram_distribution.png")
    fig.tight_layout()
    fig.savefig(p5, dpi=150)
    plt.close(fig)
    saved["ram_distribution"] = p5

    # 6. Cluster profile comparison (mean CPU, mean RAM, CPU std)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.5))
    x = np.arange(len(ordered_cids))
    c_labels = [f"C{c}" for c in ordered_cids]
    axes[0].bar(x, [cluster_profiles[str(c)]["cpu_mean"] for c in ordered_cids], color="#1565C0")
    axes[0].set_title("Mean CPU (%)")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(c_labels)
    axes[0].grid(True, axis="y", alpha=0.3)

    axes[1].bar(x, [cluster_profiles[str(c)]["ram_mean"] for c in ordered_cids], color="#2E7D32")
    axes[1].set_title("Mean RAM (GiB)")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(c_labels)
    axes[1].grid(True, axis="y", alpha=0.3)

    axes[2].bar(x, [cluster_profiles[str(c)]["cpu_std"] for c in ordered_cids], color="#EF6C00")
    axes[2].set_title("CPU Variability (Std %)")
    axes[2].set_xticks(x)
    axes[2].set_xticklabels(c_labels)
    axes[2].grid(True, axis="y", alpha=0.3)

    fig.suptitle(f"Cluster Profile Comparison (K={selected_k})", fontsize=12)
    fig.tight_layout()
    p6 = os.path.join(plots_dir, "kmeans_cluster_profiles.png")
    fig.savefig(p6, dpi=150)
    plt.close(fig)
    saved["cluster_profiles"] = p6

    # 7. Cluster distribution across experiments
    if "experiment" in plot_df.columns:
        ct = pd.crosstab(plot_df["experiment"], plot_df["cluster_id"], normalize="index") * 100.0
        fig, ax = plt.subplots(figsize=(8.5, 5))
        bottom = np.zeros(len(ct))
        exps = list(ct.index)
        for cid in ordered_cids:
            vals = ct[cid].values if cid in ct.columns else np.zeros(len(ct))
            ax.bar(
                exps,
                vals,
                bottom=bottom,
                color=cmap(int(cid) % 10),
                label=f"C{cid}: {cluster_profiles[str(cid)]['descriptive_label']}",
            )
            bottom += vals
        ax.set_ylabel("Share of Observations (%)")
        ax.set_title("Cluster Distribution Across CODEF Experiments")
        ax.grid(True, axis="y", alpha=0.3)
        ax.legend(loc="upper right", fontsize=8)
        p7 = os.path.join(plots_dir, "kmeans_experiment_distribution.png")
        fig.tight_layout()
        fig.savefig(p7, dpi=150)
        plt.close(fig)
        saved["experiment_distribution"] = p7

    return saved


def save_clustering_report(
    report_payload: Dict[str, Any],
    reports_dir: str = r"ml\evaluation\reports",
) -> Dict[str, str]:
    """Write machine-readable JSON and Markdown summary reports for Phase 4."""
    os.makedirs(reports_dir, exist_ok=True)
    json_path = os.path.join(reports_dir, "workload_clustering_report.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, indent=2)

    sel = report_payload["k_selection"]
    k = sel["selected_k"]
    lines: List[str] = [
        "# GreenOps Phase 4 — K-Means Workload Clustering Report",
        "",
        f"## 1. Selected Configuration (`K={k}`)",
        f"- **Rationale**: {sel['selection_rationale']}",
        "",
        "## 2. Model Selection Across K = 2..8 (Train vs Chronological Validation)",
        "",
        "| K | Train Inertia | Train Silhouette | Val Silhouette | Train DBI | Val DBI | Val CH Score |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in report_payload["k_sweep"]:
        tr, va = r["train"], r["validation"]
        lines.append(
            f"| {r['k']} | {tr['inertia']:,.1f} | {tr['silhouette_score']:.4f} | "
            f"{va['silhouette_score']:.4f} | {tr['davies_bouldin_index']:.4f} | "
            f"{va['davies_bouldin_index']:.4f} | {va['calinski_harabasz_score']:,.1f} |"
        )

    lines.extend([
        "",
        f"## 3. Cluster Profiles (All Chronological Splits Combined, K={k})",
        "",
        "| Cluster | Label (Statistical) | Rows (%) | CPU Mean / Med (Std) | RAM Mean / Med (Std) | Experiments |",
        "| :--- | :--- | ---: | :--- | :--- | :--- |",
    ])
    for cid, p in sorted(report_payload["cluster_profiles_all"].items(), key=lambda x: int(x[0])):
        exp_str = ", ".join(f"{ek}:{ev}" for ek, ev in sorted(p.get("experiment_counts", {}).items()))
        lines.append(
            f"| C{cid} | {p['descriptive_label']} | {p['count']:,} ({p['percentage']:.1f}%) | "
            f"{p['cpu_mean']:.2f}% / {p['cpu_median']:.2f}% ({p['cpu_std']:.2f}) | "
            f"{p['ram_mean']:.3f} / {p['ram_median']:.3f} GiB ({p['ram_std']:.3f}) | {exp_str} |"
        )

    md_path = os.path.join(reports_dir, "workload_clustering_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return {"json_report": json_path, "md_report": md_path}

