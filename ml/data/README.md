# GreenOps ML Datasets

This directory manages benchmark datasets, raw telemetry streams, adapters, and processed time-series features for the GreenOps machine learning subsystem.

- **Primary Goal**: Supply clean, synchronized, leakage-free time-series features for resource utilization forecasting, anomaly detection, and workload classification.
- **Hardware Profile**: Optimized for systems with 8 GB RAM using chunked I/O, downcast numerical types (`float32`), and boundary-aware operations.

---

## 1. Raw Dataset Sources & Structure

### A. AIClusterKPI (`ml/data/raw/AIClusterKPI/`)
- **Source**: Enterprise cloud AI cluster KPI benchmark.
- **Files Discovered**: 4 CSV files (Total ~11.5 MB uncompressed, ~20,600 total timestamps):
  - `groundtruth.csv` (598 rows): Anomaly event intervals across cluster nodes.
  - `test.csv` (3,029 rows): Test telemetry with ground-truth binary `label` and `event_id`.
  - `train1.csv` (11,089 rows): Unlabeled continuous cluster telemetry stream (Part 1).
  - `train2.csv` (6,482 rows): Unlabeled continuous cluster telemetry stream (Part 2).
- **Nodes Monitored**: 7 distinct physical/worker nodes: `N1`, `N2`, `N3`, `N4`, `N6`, `N7`, `N8` (note: `N5` is excluded/non-existent in the cluster topology).
- **Available Columns**:
  - Per-node CPU utilization: `cpu-N1` through `cpu-N8`
  - Per-node available memory: `mem_gb-N1` through `mem_gb-N8`
  - Per-node disk activity: `disk_io-N1` through `disk_io-N8`
  - Per-node network inbound: `net_in-N1` through `net_in-N8`
  - Cluster-level metrics: `cluster_pending_cluster`, `cluster_api_latency_cluster`, `cluster_restarts_cluster`
  - Test labels: `label` (0 = normal/routine, 1 = anomaly), `event_id` (workload/event name)
- **Measurement Units**:
  - `cpu`: Percentage utilization `[0.0 - 100.0%]`.
  - `mem_gb`: Available memory in **Gigabytes (GB)**. Preserved in GB as documented; nodes have ~256 GB total capacity.
  - `disk_io`: Disk I/O wait / activity index.
  - `net_in`: Network inbound traffic in **Megabytes per second (MB/s)**.
  - `cluster_pending_cluster`: Integer count of pending pods/tasks.
  - `cluster_api_latency_cluster`: API server round-trip latency in milliseconds (ms).
  - `cluster_restarts_cluster`: Cumulative count of container restarts.
- **Observed Sampling Interval**: Exactly **60.0 seconds** (1-minute uniform intervals).

---

### B. CODEF Kubernetes Experiments (`ml/data/raw/CODEF/HEU-101092696-CODECO-CODEF/`)
- **Source**: CODECO EU Horizon Project (Grant Agreement 101092696), published on IEEE DataPort. Telemetry collected from Kubernetes clusters (kubeadm and K3s) with Calico and Flannel CNIs.
- **Files Discovered**: 363 total files (360 CSVs, 2 TXT baseline logs, 1 Markdown README):
  - `Experiment_1` (Mixed Workload, Vanilla K8s, Calico/Flannel):
    - `CPU/`: 80 CSV files (59 active stress/pod-scaling runs, 21 idle runs).
    - `RAM/`: 40 CSV files (21 active runs, 19 idle runs).
    - Total rows: 48,808 CPU, 23,520 RAM.
  - `Experiment_2` (Two-Stage Mixed Workload, K3s, Flannel):
    - `CPU/`: 51 CSV files (1-hour windows sampled every 5s).
    - `RAM/`: 53 CSV files (51 matched runs + 2 baseline logs).
    - Total rows: 32,931 CPU, 34,252 RAM.
  - `Experiment_3` (Dynamic Workload Profiles: stable-low, brief-high, long-medium):
    - `CPU/`: 68 CSV files (60 basic single-metric + 8 joinbyfield category breakdowns).
    - `RAM/`: 68 CSV files (60 basic single-metric + 8 joinbyfield memory breakdowns).
    - Total rows: 47,210 CPU, 47,206 RAM.
- **Actual Column Names & Raw Formats**:
  - `Time`: Datetime string format (`YYYY-MM-DD HH:MM:SS`).
  - CPU Basic: `Busy User` formatted as string with percentage (e.g. `'22.9%'`).
  - CPU Idle: `Idle` formatted as string with percentage (e.g. `'96.9%'`).
  - CPU Joinbyfield: `Busy System`, `Busy User`, `Busy Iowait`, `Busy IRQs`, `Busy Other`, `Idle` (all with `%`).
  - RAM Basic: `Used` formatted as string with unit (e.g. `'1.04 GiB'`, `'891 MiB'`, `'1024 B'`).
  - RAM Idle: `Free` formatted as string with unit (e.g. `'192 MiB'`).
  - RAM Joinbyfield: `Total`, `Used`, `Cache + Buffer`, `Free`, `Swap used` (with binary byte units).
- **Measurement Units**:
  - CPU: Float percentage `[0.0 - 100.0%]`.
  - RAM: Normalized to **GiB (Gibibytes)**:
    - Values with `GiB` / `GB` kept as float.
    - Values with `MiB` / `MB` divided by 1024.0.
    - Values with `B` / `Bytes` divided by 1024.0^3.
- **Observed Sampling Intervals**:
  - `Experiment_1`: Modal interval is **30.0 seconds** (with occasional 60.0s gap intervals).
  - `Experiment_2`: Modal interval is **5.0 seconds** (uniform 721 points per 1-hour session).
  - `Experiment_3`: Modal interval is **5.0 seconds** (uniform 721 points per 1-hour session).

---

## 2. Data Cleaning & Normalization Decisions

1. **Negative CPU Utilization Clamping (AIClusterKPI)**:
   - *Observation*: In raw telemetry, CPU metrics exhibited sporadic negative values (e.g. -22.68% in `train1.csv`, -12.30% in `train2.csv`, and -674.64% in `test.csv`).
   - *Root Cause Analysis*: A physical CPU cannot execute negative instructions. These glitches arise from Prometheus counter resets or NTP step adjustments when `rate(node_cpu_seconds_total[...])` yields negative derivatives during container restarts or log rotations.
   - *Decision*: Clamped physically impossible values `< 0.0` to `0.0` using `AIClusterKPIAdapter.clean_telemetry()`. The underlying anomaly flag (`label=1`) and subsequent real spikes (e.g. 98.75%) are preserved.
2. **Network Inbound Unit Standardization (AIClusterKPI)**:
   - *Observation*: In `train1.csv`, rows 0 to 829 recorded values between 1,000,000 and 96,826,694, whereas all subsequent rows in `train1`, `train2`, and `test` ranged between 0.02 and 177.4.
   - *Root Cause Analysis*: During initial deployment, the scraping daemon pushed raw `Bytes/s` instead of `Megabytes/s` (`MB/s`). When divided by 1,000,000, the distribution matches normal operational network traffic (1.5 - 96.8 MB/s).
   - *Decision*: Values `> 10,000` are divided by `1,000,000.0` to normalize all network traffic into uniform `MB/s`.
3. **Memory Units & Preserved Scale**:
   - `AIClusterKPI` `mem_gb` represents *available free/buffer memory in GB*. Per prompt instructions, this is preserved in GB and not converted into percentage because static physical RAM capacities were not explicitly pinned in raw telemetry.
   - `CODEF` RAM measurements (`GiB`, `MiB`, `B`) are parsed and converted to standard `GiB` float representations.
4. **Duplicates and Missing Values**:
   - Both datasets had **0 NaN values** across all raw numeric columns.
   - Timestamps were checked for duplication: **0 duplicate timestamps** were detected.
   - Timestamp sorting was applied to enforce strict chronological order.

---

## 3. Processed Datasets Layout (`ml/data/processed/`)

All processed files are generated by `ml/scripts/preprocess_all.py`:

```
ml/data/processed/
├── dataset_inspection_summary.json       # Machine-readable summary of all datasets
│
├── AIClusterKPI/
│   ├── groundtruth_cleaned.csv           # Cleaned anomaly intervals
│   ├── test_cleaned.csv                  # Cleaned wide test set with labels
│   ├── train1_cleaned.csv                # Cleaned wide train1 set
│   ├── train2_cleaned.csv                # Cleaned wide train2 set
│   ├── train_node_level.csv              # Unified 7-node long-format training series (122,997 rows)
│   ├── test_node_level.csv               # Unified 7-node long-format test series (21,203 rows)
│   └── train_node_features.csv           # Feature-engineered training set (122,997 rows, 81 columns)
│
└── CODEF/
    ├── experiment_1_cleaned.csv          # Exp 1 paired CPU/RAM series (30s intervals)
    ├── experiment_2_cleaned.csv          # Exp 2 two-stage series (5s intervals)
    ├── experiment_3_cleaned.csv          # Exp 3 dynamic profiles series (5s intervals)
    ├── all_experiments_cleaned.csv       # Unified multi-experiment dataset
    └── experiment_2_features.csv         # Feature-engineered Exp 2 series (32,930 rows, 50 columns)
```

---

## 4. Feature Engineering & Anti-Leakage Safeguards

Implemented in [`ml/features/time_series_features.py`](file:///c:/Users/Aarav%20Pandey/OneDrive/Desktop/aaravproject/CAA%20GREEN%20OPS/GreenOps/ml/features/time_series_features.py):
- **Lag Features**: Strictly backward-looking shifts (`target(t - 1)`, `target(t - 2)`, `target(t - 3)`, `target(t - 5)`).
- **Rolling Statistics**: Trailing windows only (`rolling(w, closed='right')`).
- **Cyclical Temporal Features**: Continuous sine/cosine transforms for hour of day (`hour_sin`, `hour_cos`) and day of week (`day_sin`, `day_cos`).
- **Boundary Protection**:
  - Lags and rolling statistics are calculated within isolated entity groups (`node_id` or `run_id`).
  - Features **never leak** across node, worker, or experiment boundaries.
  - **Timestamp Gap Protection**: If a time difference exceeds `3.0 * sampling_interval_sec` (e.g. server maintenance or separate experiment sessions), the window resets, preventing stale historical values from leaking into fresh sessions.

---

## 5. Dataset Limitations & Future Considerations

1. **AIClusterKPI Missing Node `N5`**: Nodes are labeled `N1, N2, N3, N4, N6, N7, N8`. `N5` was taken out of service or decommissioned. Models must not assume contiguous integer node indexing.
2. **AIClusterKPI Train/Test Temporal Gap**: `train1` (March 31 - April 8), `train2` (April 8 - April 13), and `test` (April 26 - April 29) contain multi-day gaps between splits. Features must be generated within contiguous segments or reset at gap boundaries.
3. **CODEF Experiment 1 Partial RAM Coverage**: 80 CPU files were recorded but only 40 RAM files. 40 runs are CPU-stress-only experiments with no RAM stream.
4. **CODEF Heterogeneous Sampling**: Experiment 1 is sampled at 30 seconds, while Experiments 2 and 3 are sampled at 5 seconds. Multi-task or unified cross-experiment models must resample or specify the sampling frequency as an explicit conditioning feature.
