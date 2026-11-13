# GreenOps Phase 4 — Workload Classification / Clustering (`K-Means`)

## 1. Purpose & Unsupervised Clarification
This module provides **unsupervised workload clustering** on Kubernetes/cloud resource telemetry from the **CODEF** dataset using `StandardScaler` + `KMeans`.

> **Important distinction**: K-Means assigns each observation window to its nearest Euclidean centroid in standardized telemetry space (`assignment_type = "unsupervised_kmeans_cluster"`). Cluster IDs (`C0`, `C1`, `C2`) represent **empirical telemetry operating regimes**, not supervised ground-truth application labels, and the predictor intentionally omits fabricated probability or confidence percentages.

## 2. Dataset & Chronological Split (CODEF)
- **Source**: `ml/data/processed/CODEF/all_experiments_cleaned.csv` loaded via Phase 1/3 utilities (`_load_clean_codef`).
- **Cleaning & Deduplication**:
  - Retained rows with paired valid `cpu_utilization_pct` and `mem_used_gib` (`85,430` rows before warmup).
  - Excluded `8` duplicate `Experiment_3` `dynamic_joinbyfield` runs (`dedup_excluded_runs = 8`), yielding `130` unique paired runs across `Experiment_1`, `Experiment_2`, and `Experiment_3` (`5.0s` and `30.0s` sampling intervals).
  - After isolated per-run `300s` rolling/lag warmup, **`77,930`** usable rows remain.
- **Zero-Overlap Chronological Partitioning**:
  - **Train**: `49,646` rows across `85` runs (`2025-06-02T23:07:00` to `2025-08-30T18:55:00`, Experiments 1–3)
  - **Validation**: `10,757` rows across `17` runs (`2025-08-30T19:10:00` to `2025-08-31T03:25:00`, Experiment 3)
  - **Test**: `17,527` rows across `28` runs (`2025-08-31T03:25:00` to `2025-08-31T18:03:30`, Experiment 3)

## 3. Feature Engineering & Scaling Choice
### Selected 9 Causal Features (`WorkloadFeatureBuilder`)
1. `cpu_utilization_pct` — instantaneous CPU (%)
2. `mem_used_gib` — instantaneous RAM (GiB)
3. `cpu_to_ram_ratio` — CPU (%) divided by `max(mem_used_gib, 0.05)`
4. `cpu_utilization_pct_roll_mean_300s` — causal 300s trailing CPU mean
5. `cpu_utilization_pct_roll_std_300s` — causal 300s trailing CPU volatility
6. `mem_used_gib_roll_mean_300s` — causal 300s trailing RAM mean
7. `mem_used_gib_roll_std_300s` — causal 300s trailing RAM volatility
8. `cpu_trend_300s` — `cpu_utilization_pct(t) - cpu_utilization_pct(t - 300s)`
9. `mem_trend_300s` — `mem_used_gib(t) - mem_used_gib(t - 300s)`

### Removed Features Rationale
- Identifiers (`timestamp`, `run_id`, `worker_id`, `experiment`, `cni`) removed so clusters cannot partition by run names or dates.
- Cyclical calendar encodings (`hour_sin/cos`, `day_sin/cos`) removed so clustering captures resource behavior rather than wall-clock timestamps.
- Intermediate redundant lags (`30s`, `60s`, `180s`) and overlapping `60s`/`600s` windows removed to reduce multi-collinear Euclidean feature dominance.

### Scaling Choice (`StandardScaler`)
- Fit **strictly on the Train split** (`49,646` rows).
- Chosen over `RobustScaler` because small-IQR RAM derivatives (`mem_used_gib_roll_std_300s`, `mem_trend_300s`) would otherwise expand into extreme `±8` IQR values and disproportionately dominate Euclidean centroid distances relative to CPU utilization.

## 4. Model Selection (`K = 2..8`) & Final Evaluation
Swept `K = 2..8` (`n_init=10`, `max_iter=300`, `random_state=42`, silhouette `sample_size=5000`) across Train and chronological Validation:

| K | Train Inertia | Train Silhouette | Val Silhouette | Train DBI | Val DBI | Val CH Score |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 341,185.8 | 0.3303 | 0.2661 | 1.3530 | 1.6869 | 1,930.6 |
| **3** | **246,814.8** | **0.3870** | **0.6580** | **1.1461** | **0.9860** | **16,300.4** |
| 4 | 217,070.6 | 0.2970 | 0.5458 | 1.2044 | 1.0509 | 11,141.7 |
| 5 | 190,324.2 | 0.3193 | 0.5081 | 1.2448 | 1.0753 | 8,689.9 |
| 6 | 165,009.7 | 0.3373 | 0.4901 | 1.0865 | 1.1035 | 8,887.7 |
| 7 | 139,995.7 | 0.3646 | 0.5206 | 1.0088 | 1.0438 | 8,314.1 |
| 8 | 128,032.3 | 0.3234 | 0.3536 | 0.9938 | 1.2812 | 6,678.2 |

- **Selected `K = 3`**: Peaks on both Train & Validation Silhouette (`mean 0.5225`), Validation Davies-Bouldin (`0.9860`), and Validation Calinski-Harabasz (`16,300.42`).
- **Held-Out Test (`K = 3`, `17,527` rows)**:
  - Silhouette: `0.2252` | Davies-Bouldin: `0.8424` | Calinski-Harabasz: `13,044.49` | Inertia: `360,029.56`
  - Validation 99th-percentile centroid distance threshold: **`5.9842`** (`test_pct_above_val_p99 = 28.30%`, flagging novel/intense late Experiment 3 windows).

## 5. Observed Cluster Profiles (All 77,930 Rows)
- **Cluster 0 — `Moderate CPU / Moderate RAM (Steady)`**: `47,278` rows (`60.7%`) | CPU mean `6.73%` (med `5.30%`, std `5.48%`), RAM mean `0.889 GiB` (med `0.755 GiB`) | Present across Exp 1 (`6,593`), Exp 2 (`19,855`), Exp 3 (`20,830`).
- **Cluster 1 — `High CPU / Moderate RAM (Variable)`**: `16,697` rows (`21.4%`) | CPU mean `43.89%` (med `39.40%`, std `25.47%`, avg `+8.45%` 5-min ramp), RAM mean `0.991 GiB` | Concentrated in Exp 2 (`9,354`) and Exp 3 (`7,326`), nearly absent in Exp 1 (`17`).
- **Cluster 2 — `Moderate CPU / High RAM (Steady)`**: `13,955` rows (`17.9%`) | CPU mean `17.22%` (med `17.00%`), RAM mean `2.046 GiB` (med `2.070 GiB`, std `0.329 GiB`) | Present in Exp 1 (`4,272`) and Exp 3 (`9,683`), absent from Exp 2 (`0`).

## 6. Inference Usage
```python
from ml.inference.workload_predictor import WorkloadClusterPredictor

predictor = WorkloadClusterPredictor()
result = predictor.predict_latest(recent_run_df)
# Requires >= 300s of continuous history with timestamp, cpu_utilization_pct, mem_used_gib
```

## 7. Saved Artifacts & Reports
- Model & Scaler: `ml/artifacts/workload_classification/kmeans_model.joblib`, `ml/artifacts/workload_classification/scaler.joblib`
- Metadata: `ml/artifacts/workload_classification/clustering_metadata.json`
- Reports: `ml/evaluation/reports/workload_clustering_report.json`, `ml/evaluation/reports/workload_clustering_report.md`
- Plots (`ml/evaluation/plots/`): `kmeans_elbow_curve.png`, `kmeans_silhouette_vs_k.png`, `kmeans_cpu_ram_scatter.png`, `kmeans_cpu_distribution.png`, `kmeans_ram_distribution.png`, `kmeans_cluster_profiles.png`, `kmeans_experiment_distribution.png`

## 8. Limitations
- Euclidean K-Means enforces spherical, hard boundaries in 9D space and may split transitional ramping periods sharply.
- Later chronological Experiment 3 Test runs exhibit higher intensity/variance (`28.30%` > validation p99 distance `5.9842`); downstream consumers should treat `is_distant_outlier=True` predictions as unfamiliar operating regimes.

