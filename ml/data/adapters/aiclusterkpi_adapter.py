"""
AIClusterKPI Dataset Adapter for GreenOps ML Module.
Handles loading, inspecting, cleaning, unit normalization, and node-level
reformatting for AIClusterKPI benchmark datasets.
"""

import os
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
import numpy as np
from ml.data.adapters.base_adapter import BaseDatasetAdapter


class AIClusterKPIAdapter(BaseDatasetAdapter):
    """Adapter for AIClusterKPI telemetry, training, testing, and ground-truth sets."""

    EXPECTED_FILES = ["groundtruth.csv", "test.csv", "train1.csv", "train2.csv"]
    NODES = ["N1", "N2", "N3", "N4", "N6", "N7", "N8"]
    KPI_PREFIXES = ["cpu", "mem_gb", "disk_io", "net_in"]
    CLUSTER_METRICS = ["cluster_pending_cluster", "cluster_api_latency_cluster", "cluster_restarts_cluster"]

    def __init__(self, raw_data_dir: str = r"ml\data\raw\AIClusterKPI"):
        super().__init__(raw_data_dir)

    def discover_files(self) -> List[str]:
        """Discovers existing raw CSV files in AIClusterKPI directory."""
        found = []
        for fname in self.EXPECTED_FILES:
            p = os.path.join(self.raw_data_dir, fname)
            if os.path.exists(p):
                found.append(p)
        return found

    def inspect(self) -> Dict[str, Any]:
        """Inspects all 4 AIClusterKPI files and gathers structural metadata."""
        discovered = self.discover_files()
        report = {
            "dataset_name": "AIClusterKPI",
            "files_discovered": len(discovered),
            "files": {},
            "nodes": self.NODES,
            "sampling_intervals_sec": {},
            "units": {
                "cpu": "percentage [0-100]",
                "mem_gb": "Gigabytes (GB) available memory",
                "disk_io": "Disk I/O wait / activity index",
                "net_in": "Megabytes per second (MB/s)",
                "cluster_pending_cluster": "count of pending pods",
                "cluster_api_latency_cluster": "milliseconds (ms)",
                "cluster_restarts_cluster": "count of container restarts"
            }
        }

        for fpath in discovered:
            fname = os.path.basename(fpath)
            # Memory-efficient reading of head and info
            df = pd.read_csv(fpath)
            time_col = "timestamp" if "timestamp" in df.columns else "start_time"
            interval = self.calculate_sampling_interval(df, time_col=time_col)
            
            report["files"][fname] = {
                "total_rows": int(len(df)),
                "total_columns": int(len(df.columns)),
                "columns": list(df.columns),
                "missing_values": int(df.isna().sum().sum()),
                "duplicate_timestamps": int(df[time_col].duplicated().sum()) if time_col in df.columns else 0,
                "time_range_start": str(df[time_col].min()) if time_col in df.columns else None,
                "time_range_end": str(df[time_col].max()) if time_col in df.columns else None,
                "sampling_interval_sec": interval
            }
            report["sampling_intervals_sec"][fname] = interval

        return report

    def clean_telemetry(self, df: pd.DataFrame, is_train1: bool = False) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Cleans a telemetry dataframe:
        - Parses and sorts timestamps.
        - Clamps invalid negative CPU utilization (monitoring counter reset glitches).
        - Normalizes raw Byte/s bursts in net_in to MB/s (train1 rows 0-829).
        - Preserves memory in GB.
        - Downcasts numeric types to float32 for 8 GB RAM efficiency.
        """
        df = df.copy()
        cleaning_stats = {
            "initial_rows": len(df),
            "negative_cpu_clamped": 0,
            "net_in_scaled_from_bytes": 0,
            "duplicates_removed": 0
        }

        # 1. Parse and sort timestamps
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        dup_count = df["timestamp"].duplicated().sum()
        if dup_count > 0:
            df = df.drop_duplicates(subset=["timestamp"], keep="first")
            cleaning_stats["duplicates_removed"] = int(dup_count)
        df = df.sort_values("timestamp").reset_index(drop=True)

        # 2. Fix invalid negative CPU utilization
        cpu_cols = [c for c in df.columns if c.startswith("cpu-")]
        for c in cpu_cols:
            neg_mask = df[c] < 0.0
            neg_count = neg_mask.sum()
            if neg_count > 0:
                cleaning_stats["negative_cpu_clamped"] += int(neg_count)
                # Clamp negative CPU rates to 0.0
                df.loc[neg_mask, c] = 0.0

        # 3. Normalize net_in unit inconsistencies (train1 raw Bytes/s -> MB/s)
        net_cols = [c for c in df.columns if c.startswith("net_in-")]
        for c in net_cols:
            byte_mask = df[c] > 10000.0  # Values > 10,000 are raw Bytes/s
            byte_count = byte_mask.sum()
            if byte_count > 0:
                cleaning_stats["net_in_scaled_from_bytes"] += int(byte_count)
                df.loc[byte_mask, c] = df.loc[byte_mask, c] / 1000000.0

        # 4. Downcast numerics
        df = self.downcast_numeric(df)
        cleaning_stats["final_rows"] = len(df)
        return df, cleaning_stats

    def clean_groundtruth(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """Cleans groundtruth.csv event intervals."""
        df = df.copy()
        df["start_time"] = pd.to_datetime(df["start_time"])
        df["end_time"] = pd.to_datetime(df["end_time"])
        df = df.sort_values("start_time").reset_index(drop=True)
        stats = {
            "initial_rows": len(df),
            "final_rows": len(df),
            "anomaly_intervals": int((df["is_anomaly"] == 1).sum()),
            "routine_event_intervals": int((df["is_anomaly"] == 0).sum())
        }
        return df, stats

    def load_and_clean(self) -> Dict[str, pd.DataFrame]:
        """Loads and cleans all AIClusterKPI datasets."""
        results = {}
        for fname in self.EXPECTED_FILES:
            fpath = os.path.join(self.raw_data_dir, fname)
            if not os.path.exists(fpath):
                continue
            df_raw = pd.read_csv(fpath)
            if fname == "groundtruth.csv":
                cleaned, _ = self.clean_groundtruth(df_raw)
            else:
                is_train1 = (fname == "train1.csv")
                cleaned, _ = self.clean_telemetry(df_raw, is_train1=is_train1)
            key = fname.replace(".csv", "")
            results[key] = cleaned
        return results

    def melt_to_node_level(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Transforms wide multi-node telemetry (cpu-N1, mem_gb-N1, ...) into
        long-form node-level time series suitable for per-node models.
        Columns: [timestamp, node_id, cpu_utilization_pct, mem_available_gb,
                  disk_io_wait, net_in_mbps, cluster_pending, cluster_latency, cluster_restarts]
        """
        node_dfs = []
        cluster_cols = [c for c in self.CLUSTER_METRICS if c in df.columns]
        
        has_labels = "label" in df.columns
        label_cols = ["label", "event_id"] if has_labels else []

        for node in self.NODES:
            cpu_c = f"cpu-{node}"
            mem_c = f"mem_gb-{node}"
            disk_c = f"disk_io-{node}"
            net_c = f"net_in-{node}"
            
            if not all(c in df.columns for c in [cpu_c, mem_c, disk_c, net_c]):
                continue
                
            cols_to_extract = ["timestamp", cpu_c, mem_c, disk_c, net_c] + cluster_cols + label_cols
            node_df = df[cols_to_extract].copy()
            node_df.rename(columns={
                cpu_c: "cpu_utilization_pct",
                mem_c: "mem_available_gb",
                disk_c: "disk_io_wait",
                net_c: "net_in_mbps",
                "cluster_pending_cluster": "cluster_pending",
                "cluster_api_latency_cluster": "cluster_api_latency",
                "cluster_restarts_cluster": "cluster_restarts"
            }, inplace=True)
            node_df["node_id"] = node
            node_dfs.append(node_df)

        combined = pd.concat(node_dfs, ignore_index=True)
        combined = combined.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        return self.downcast_numeric(combined)

    @staticmethod
    def align_groundtruth_node_level(
        test_node_df: pd.DataFrame, groundtruth_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Aligns groundtruth.csv anomaly intervals to node-level test observations
        by matching both node identifier and inclusive timestamp range [start_time, end_time].

        Benign operational events (is_anomaly == 0, e.g., Metric_Scraping, Log_Rotation)
        keep gt_is_anomaly = 0 while recording their event name in gt_event.
        """
        df = test_node_df.copy()
        gt = groundtruth_df.copy()
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        gt["start_time"] = pd.to_datetime(gt["start_time"])
        gt["end_time"] = pd.to_datetime(gt["end_time"])

        df["gt_is_anomaly"] = np.int32(0)
        df["gt_event"] = "normal"

        # First mark benign events where not anomalous
        for _, row in gt[gt["is_anomaly"] == 0].iterrows():
            mask = (
                (df["node_id"] == row["node"])
                & (df["timestamp"] >= row["start_time"])
                & (df["timestamp"] <= row["end_time"])
            )
            df.loc[mask, "gt_event"] = str(row["event"])

        # Then mark confirmed anomalies (takes precedence over benign overlap on same node)
        for _, row in gt[gt["is_anomaly"] == 1].iterrows():
            mask = (
                (df["node_id"] == row["node"])
                & (df["timestamp"] >= row["start_time"])
                & (df["timestamp"] <= row["end_time"])
            )
            df.loc[mask, "gt_is_anomaly"] = np.int32(1)
            df.loc[mask, "gt_event"] = str(row["event"])

        return df

    def save_processed(self, output_dir: str = r"ml\data\processed\AIClusterKPI") -> Dict[str, str]:
        """Saves cleaned and transformed datasets into processed directory."""
        os.makedirs(output_dir, exist_ok=True)
        cleaned_dict = self.load_and_clean()
        saved_paths = {}

        for key, df in cleaned_dict.items():
            csv_path = os.path.join(output_dir, f"{key}_cleaned.csv")
            parquet_path = os.path.join(output_dir, f"{key}_cleaned.parquet")
            
            # Save CSV
            df.to_csv(csv_path, index=False)
            # Save Parquet for fast memory-efficient loading on 8 GB RAM
            try:
                df.to_parquet(parquet_path, index=False)
            except Exception:
                pass
            saved_paths[key] = csv_path

        # Also create long-form node-level datasets for training and testing
        if "train1" in cleaned_dict and "train2" in cleaned_dict:
            train_combined = pd.concat([cleaned_dict["train1"], cleaned_dict["train2"]], ignore_index=True)
            train_combined = train_combined.sort_values("timestamp").reset_index(drop=True)
            train_node_level = self.melt_to_node_level(train_combined)
            node_csv = os.path.join(output_dir, "train_node_level.csv")
            node_parquet = os.path.join(output_dir, "train_node_level.parquet")
            train_node_level.to_csv(node_csv, index=False)
            try:
                train_node_level.to_parquet(node_parquet, index=False)
            except Exception:
                pass
            saved_paths["train_node_level"] = node_csv

        if "test" in cleaned_dict:
            test_node_level = self.melt_to_node_level(cleaned_dict["test"])
            node_test_csv = os.path.join(output_dir, "test_node_level.csv")
            node_test_parquet = os.path.join(output_dir, "test_node_level.parquet")
            test_node_level.to_csv(node_test_csv, index=False)
            try:
                test_node_level.to_parquet(node_test_parquet, index=False)
            except Exception:
                pass
            saved_paths["test_node_level"] = node_test_csv

        return saved_paths

