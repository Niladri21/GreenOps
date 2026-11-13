# Trained Models

This directory contains serialized machine learning models used by GreenOps.

Technology: Scikit-learn, Joblib

---

## Anomaly Detection (`anomaly_detection/isolation_forest_detector.py`)

Implemented in Phase 2 using `AIClusterKPI` (`ml/data/raw/AIClusterKPI/`, cleaned via Phase 1 `AIClusterKPIAdapter`).

### Architecture & Selected Features
- **Model**: Global `IsolationForest` (`n_estimators=200`, `max_samples=256`, `contamination=0.02`, `random_state=42`, `n_jobs=1`) paired with `RobustScaler`.
- **Training Baseline**: Fitted strictly on combined `train1` + `train2` node-level telemetry (`122,927` rows after dropping 70 warm-up/gap rows across the 7 nodes `N1, N2, N3, N4, N6, N7, N8`). Hyperparameters were validated chronologically (`train1` fit -> `train2` validation, `train1` flag rate `2.00%` -> `train2` `3.05%`) without touching held-out `test.csv` or `groundtruth.csv`.
- **15 Leakage-Free Features** (`AnomalyFeatureBuilder`, strictly trailing windows with 180s gap isolation):
  - Verified Raw KPIs (4): `cpu_utilization_pct` (%), `mem_available_gb` (GB), `disk_io_wait` (I/O wait index), `net_in_mbps` (MB/s).
  - Trailing Deviations (`x - mean_{t-30..t-1}`, 4): `cpu_utilization_pct_dev30`, `mem_available_gb_dev30`, `disk_io_wait_dev30`, `net_in_mbps_dev30`.
  - Short-Horizon Differences (4): `cpu_utilization_pct_diff1`, `mem_available_gb_diff1`, `mem_available_gb_diff5`, `net_in_mbps_diff1`.
  - 5-Minute Trailing Volatility (3): `cpu_utilization_pct_roll_std5`, `disk_io_wait_roll_std5`, `net_in_mbps_roll_std5`.

### Score Interpretation & Severity Rules
- `raw_score_samples = IsolationForest.score_samples(X_scaled)` (lower = shorter average isolation path length = more anomalous).
- `anomaly_score = offset_ - raw_score_samples` (equivalent to `-decision_function(X)`).
  - `anomaly_score > 0.0` triggers `anomaly_flag = 1`.
  - Higher positive values indicate stronger deviation from the training baseline.
- **Severity Tiers** (derived from `train1 + train2` training baseline quantiles, stored in `ml/artifacts/anomaly/model_metadata.json`):
  - `normal`: `anomaly_flag == 0` (`raw_score >= -0.5659`)
  - `low`: flagged, between 2.0% and 1.0% training tail (`-0.6020 <= raw_score < -0.5659`)
  - `medium`: flagged, between 1.0% and 0.5% training tail (`-0.6347 <= raw_score < -0.6020`)
  - `high`: flagged, between 0.5% and 0.1% training tail (`-0.6891 <= raw_score < -0.6347`)
  - `critical`: flagged, below the 0.1% training tail (`raw_score < -0.6891`)

### Held-Out Test Evaluation (Node-Level Ground Truth Aligned)
Evaluated once on `21,203` node-timestamp observations (`1,354` true anomalies across `CPU_Sync_Stutter`, `Memory_Leak_Gradual`, `Network_Latency_Jitter`; `19,849` normals including benign `Log_Rotation` and `Metric_Scraping` events):
- **Precision**: `0.1629` | **Recall**: `0.0539` | **F1-Score**: `0.0810`
- **False Positive Rate (FPR)**: `1.89%` (`375 / 19,849`)
- **Average Precision (PR-AUC)**: `0.1149` (no-skill baseline `0.0639`)
- **Confusion Matrix**: `TN=19,474`, `FP=375`, `FN=1,281`, `TP=73`
- **Benign Event Behavior**: `Log_Rotation` (`FPR=2.12%`, 44/2,078) and `Metric_Scraping` (`FPR=1.69%`, 42/2,492) experience essentially the same false positive rate as unlabelled `normal` intervals (`1.89%`, 289/15,279), consistent with the configured `contamination=0.02` tail threshold. Node `N3` accounts for 226 of the 375 false positives due to its higher baseline network/utilization variance relative to the pooled multi-node distribution.

### Known Limitations
- **Low Recall on Subtle Node-Local Faults (`5.39%`)**: Because the global `IsolationForest` pools all 7 heterogeneous nodes without node-specific baseline normalization, localized `CPU_Sync_Stutter` (`recall=1.27%`, mean score `-0.1891`) and early-stage `Memory_Leak_Gradual` (`recall=1.04%`, mean score `-0.1163`) often fall inside the union of normal multi-node operating ranges before crossing `0.0`.
- **Single-Point Inference (`predict_single`)**: Without historical trailing context, deviation/diff/std features default to `0.0` and inference relies only on the 4 raw KPIs; batch time-series windows (`>= 30` prior minutes per node) are recommended in production.
- **Artifacts & Reports**:
  - Model & Metadata: `ml/artifacts/anomaly/isolation_forest_pipeline.joblib`, `ml/artifacts/anomaly/model_metadata.json`
  - Reports & Plots: `ml/evaluation/reports/anomaly_evaluation_report.{json,md}`, `ml/evaluation/plots/anomaly_pr_curve.png`, `ml/evaluation/plots/anomaly_score_by_event.png`
