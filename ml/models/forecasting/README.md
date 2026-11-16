# GreenOps CPU & RAM Resource Forecasting (Phase 3)

## 1. Overview
This module implements two separate `RandomForestRegressor` models predicting resource utilization **15 minutes (900 seconds) into the future** from recent Kubernetes cluster node telemetry in the **CODEF** dataset:
- **CPU Forecaster** (`ml/artifacts/forecasting/cpu_forecaster.joblib`): predicts future `cpu_utilization_pct` (`%`).
- **RAM Forecaster** (`ml/artifacts/forecasting/ram_forecaster.joblib`): predicts future `mem_used_gib` (`GiB`).

Model outputs are strictly predictions (`predicted_cpu_utilization_pct`, `predicted_ram_used_gib`) and are separated from latest observed values (`latest_measured_cpu_pct`, `latest_measured_ram_gib`) in [`ResourceForecastPrediction`](file:///c:/Users/Aarav%20Pandey/OneDrive/Desktop/aaravproject/CAA%20GREEN%20OPS/GreenOps/ml/schemas/forecasting.py).

## 2. Why Random Forest Regressor Was Selected
- Handles non-linear interactions across multi-horizon lags, volatility statistics, and cyclical time encodings without heavy memory overhead.
- Operates safely on CPU with 8 GB RAM (`n_estimators=100`, `max_depth<=16`, `min_samples_leaf=5`, `n_jobs=1`), producing deterministic Joblib artifacts without deep learning or external API dependencies.

## 3. CODEF Dataset Inspection & Inconsistencies
Used Phase 1 cleaned CODEF data (`ml/data/processed/CODEF/all_experiments_cleaned.csv`, originally ingested from `ml/data/raw/CODEF/HEU-101092696-CODECO-CODEF/`).
- **Documented vs Actual Record Counts**: The CODEF README reports `250,432` rows because CPU and RAM CSV rows are counted separately; aligning CPU and RAM by timestamp yields `128,916` rows across 199 runs (`80` in `Experiment_1`, `51` in `Experiment_2`, `68` in `Experiment_3`), of which `91,197` rows across `138` runs have paired CPU + RAM measurements (`Experiment_1` has 40 CPU-only runs and idle RAM files exporting `Free` instead of `Used`).
- **Sampling Interval Discrepancy**: The CODEF README conflicts between 30s (Overview), 5s (Data Generation), and "5 or 30 seconds" (Experiment tables). Actual timestamp differences across paired runs verify **`5.0s`** across all `Experiment_2` and `Experiment_3` runs (and 14 of 20 `Experiment_1` paired runs) and **`30.0s`** across 6 `Experiment_1` paired runs, with rare single `10.0s` / `60.0s` step irregularities.
- **Duplicate `dynamic_joinbyfield` Exports**: In `Experiment_3`, `8` `dynamic_joinbyfield` runs repeat the exact time series of 8 `dynamic_profiles` runs (exported seconds apart). These `8` redundant runs were excluded to prevent cross-split leakage, leaving **`130` unique paired runs** (`85,430` rows before warmup/horizon trimming; **`55,340` usable forecasting rows**).
- **CPU > 100% Spikes**: `48` rows across 10 runs in `Experiment_2` (`max=103.0%`) and `Experiment_3` (`max=133.0%`) exceed `100%` due to multi-core/Prometheus rate export behavior and are documented as measured dataset values.

## 4. Actual Sampling Intervals & 15-Minute Horizon Calculation
Target horizon = **`900` seconds (`15` minutes)**:
- `horizon_steps = round(900.0 / verified_interval_sec)`:
  - At **`5.0s`** cadence: **`180` samples ahead**.
  - At **`30.0s`** cadence: **`30` samples ahead**.
- Every target `(target_cpu_15m, target_ram_15m)` is aligned within its isolated `(experiment, run_id)` and filtered to ensure the actual future timestamp delta `(t_future - t)` lies strictly within `900s +/- interval_sec`, preventing off-horizon targets across gaps or run boundaries.

## 5. Feature Engineering (38 Causal Features)
Built in [`ForecastingFeatureBuilder`](file:///c:/Users/Aarav%20Pandey/OneDrive/Desktop/aaravproject/CAA%20GREEN%20OPS/GreenOps/ml/models/forecasting/random_forest_forecaster.py) by reusing [`TimeSeriesFeatureGenerator`](file:///c:/Users/Aarav%20Pandey/OneDrive/Desktop/aaravproject/CAA%20GREEN%20OPS/GreenOps/ml/features/time_series_features.py) with duration-matched step counts across `5.0s` and `30.0s` series:
- **Current Measured KPIs (2)**: `cpu_utilization_pct`, `mem_used_gib`
- **Causal Lags (8)**: `30s`, `60s`, `180s`, `300s` for CPU and RAM
- **Trailing Rolling Statistics (`mean`, `std`, `min`, `max` over `60s`, `300s`, `600s` = 24)**: for CPU and RAM (`3.0 * interval_sec` gap isolation)
- **Cyclical Time Features (4)**: `hour_sin`, `hour_cos`, `day_sin`, `day_cos`

## 6. Chronological Splitting Strategy
Runs are ordered chronologically by `(start_time, target_end_time, run_id)` and partitioned strictly at non-overlapping cutpoints where `max(earlier.target_timestamp) <= min(later.timestamp)`:
- **Train**: `85` runs (`35,217` rows), `2025-06-02T23:12:30` to `2025-08-30T18:55:00` (`Experiment_1`, `Experiment_2`, early `Experiment_3`)
- **Validation**: `17` runs (`7,697` rows), `2025-08-30T19:10:00` to `2025-08-31T03:25:00` (`Experiment_3`)
- **Test**: `28` runs (`12,426` rows), `2025-08-31T03:25:00` to `2025-08-31T18:03:30` (`Experiment_3`)

## 7. Evaluation Metrics & Persistence Baseline Comparison
Hyperparameter `max_depth` (`8, 12, 16`) was selected strictly on Validation RMSE (`max_depth=16` for CPU, `max_depth=8` for RAM):

| Target | Split | Model | MAE | RMSE | R² |
| :--- | :--- | :--- | ---: | ---: | ---: |
| CPU (%) | Validation | Persistence Baseline | 8.4997 | 13.6369 | 0.1188 |
| CPU (%) | Validation | Random Forest (`depth=16`) | **7.4305** | **11.0590** | **0.4204** |
| CPU (%) | Test | Persistence Baseline | 17.3815 | 32.1594 | -0.0851 |
| CPU (%) | Test | Random Forest (`depth=16`) | **17.2107** | **25.6653** | **0.3089** |
| RAM (GiB) | Validation | Persistence Baseline | **0.0439** | **0.0661** | **0.9935** |
| RAM (GiB) | Validation | Random Forest (`depth=8`) | 0.0809 | 0.1284 | 0.9753 |
| RAM (GiB) | Test | Persistence Baseline | **0.0232** | **0.0327** | **0.9913** |
| RAM (GiB) | Test | Random Forest (`depth=8`) | 0.0622 | 0.0823 | 0.9451 |

- **CPU**: Random Forest outperforms persistence (`RMSE` reduced by `20.19%` on Test, `R²` improved from `-0.0851` to `0.3089`).
- **RAM**: Persistence outperforms Random Forest (`Test MAE = 0.0232` vs `0.0622 GiB`, `R² = 0.9913` vs `0.9451`) because RAM varies smoothly over 15 minutes (`RMSE` of persistence is only `0.0327 GiB`), and Random Forest leaf averaging introduces minor quantization error compared to carrying forward the latest value.

## 8. Usage Example
```python
from ml.inference.forecasting_predictor import ResourceForecaster

forecaster = ResourceForecaster()
prediction = forecaster.forecast(recent_history_df)
# Keys include latest_measured_cpu_pct, latest_measured_ram_gib,
# predicted_cpu_utilization_pct, predicted_ram_used_gib, forecast_target_timestamp
```

## 9. Limitations & Assumptions
1. Because most `Experiment_2` and `Experiment_3` sessions last 60 minutes, predicting 15 minutes ahead trims the final 15 minutes of each run and initial 5 minutes for lag warmup, leaving ~40 minutes of target points per session.
2. Zero-overlap chronological splitting places all held-out validation and test sessions inside `Experiment_3` (`2025-08-30` to `2025-08-31`), where bursty `dynamic_profiles` loads cause higher CPU variance (`std=30.87%`) than earlier splits.
3. For slowly changing RAM workloads, predicting residual delta `(y(t + 15m) - y(t))` or using persistence directly outperforms raw tree predictions of absolute RAM level.
4. Inference requires at least `300s` (5 minutes; `600s` recommended) of contiguous recent telemetry at a uniform interval cleanly dividing `900s`.

