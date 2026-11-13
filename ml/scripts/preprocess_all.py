"""
Data Preprocessing and Processing Runner for GreenOps ML Module.
Executes AIClusterKPI and CODEF adapters, applies feature engineering,
and persists cleaned datasets under ml/data/processed/.
"""

import os
import sys
import json
import pandas as pd

# Ensure repository root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.data.adapters.codef_adapter import CODEFAdapter
from ml.features.time_series_features import TimeSeriesFeatureGenerator


def run_aiclusterkpi_pipeline():
    print("="*60)
    print("RUNNING AICLUSTERKPI CLEANING PIPELINE")
    print("="*60)
    adapter = AIClusterKPIAdapter()
    
    # 1. Inspect
    inspect_report = adapter.inspect()
    print(f"Discovered {inspect_report['files_discovered']} files.")
    for fname, meta in inspect_report["files"].items():
        print(f"  {fname}: {meta['total_rows']} rows, interval={meta['sampling_interval_sec']}s, missing={meta['missing_values']}")

    # 2. Save processed
    output_dir = r"ml\data\processed\AIClusterKPI"
    saved_files = adapter.save_processed(output_dir)
    print("\nSaved Processed AIClusterKPI Files:")
    for k, p in saved_files.items():
        print(f"  {k} -> {p}")

    # 3. Generate feature-engineered train dataset for node-level modeling
    train_node_path = saved_files.get("train_node_level")
    if train_node_path and os.path.exists(train_node_path):
        print("\nEngineering features on train_node_level...")
        df_node = pd.read_csv(train_node_path)
        feature_gen = TimeSeriesFeatureGenerator(
            lags=[1, 2, 3, 5],
            rolling_windows=[3, 5, 10],
            time_features=True,
            max_gap_multiplier=3.0
        )
        target_metrics = ["cpu_utilization_pct", "mem_available_gb", "disk_io_wait", "net_in_mbps"]
        featured_df = feature_gen.transform(
            df_node,
            target_cols=target_metrics,
            group_cols=["node_id"],
            time_col="timestamp",
            sampling_interval_sec=60.0
        )
        featured_path = os.path.join(output_dir, "train_node_features.csv")
        featured_df.to_csv(featured_path, index=False)
        print(f"Saved featured training set ({featured_df.shape[0]} rows, {featured_df.shape[1]} cols) -> {featured_path}")

    return inspect_report


def run_codef_pipeline():
    print("\n" + "="*60)
    print("RUNNING CODEF CLEANING PIPELINE")
    print("="*60)
    adapter = CODEFAdapter()
    
    # 1. Inspect
    inspect_report = adapter.inspect()
    print(f"Total files discovered: {inspect_report['total_files_discovered']}")
    print(f"CSV files: {inspect_report['csv_files_total']}, TXT: {inspect_report['txt_files_total']}, MD: {inspect_report['md_files_total']}")
    for exp, meta in inspect_report["experiments"].items():
        print(f"  {exp}: {meta['total_csvs']} CSVs (CPU={meta['cpu_csvs']}, RAM={meta['ram_csvs']}), intervals={meta['observed_sampling_intervals_sec']}s")

    # 2. Save processed
    output_dir = r"ml\data\processed\CODEF"
    saved_files = adapter.save_processed(output_dir)
    print("\nSaved Processed CODEF Files:")
    for k, p in saved_files.items():
        print(f"  {k} -> {p}")

    # 3. Generate feature-engineered set on Experiment 2 (two-stage workloads)
    exp2_path = saved_files.get("Experiment_2")
    if exp2_path and os.path.exists(exp2_path):
        print("\nEngineering features on CODEF Experiment 2...")
        df_exp2 = pd.read_csv(exp2_path)
        feature_gen = TimeSeriesFeatureGenerator(
            lags=[1, 2, 3, 6],
            rolling_windows=[3, 6, 12],
            time_features=True,
            max_gap_multiplier=3.0
        )
        target_metrics = [c for c in ["cpu_utilization_pct", "mem_used_gib"] if c in df_exp2.columns]
        featured_exp2 = feature_gen.transform(
            df_exp2,
            target_cols=target_metrics,
            group_cols=["run_id"],
            time_col="timestamp",
            sampling_interval_sec=5.0
        )
        featured_path = os.path.join(output_dir, "experiment_2_features.csv")
        featured_exp2.to_csv(featured_path, index=False)
        print(f"Saved featured Exp 2 set ({featured_exp2.shape[0]} rows, {featured_exp2.shape[1]} cols) -> {featured_path}")

    return inspect_report


if __name__ == "__main__":
    report_kpi = run_aiclusterkpi_pipeline()
    report_codef = run_codef_pipeline()
    
    # Save combined inspection summary report
    summary_path = r"ml\data\processed\dataset_inspection_summary.json"
    with open(summary_path, "w") as f:
        json.dump({
            "AIClusterKPI": report_kpi,
            "CODEF": report_codef
        }, f, indent=2)
    print(f"\nInspection summary successfully written to {summary_path}")
