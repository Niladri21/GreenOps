"""
CODEF Dataset Adapter for GreenOps ML Module.
Recursively discovers nested CSV files across Kubernetes experiments,
parses measurement strings (percentages, memory units), aligns CPU and RAM
streams, and generates clean time-series datasets respecting experiment boundaries.
"""

import os
import glob
import re
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
import numpy as np
from ml.data.adapters.base_adapter import BaseDatasetAdapter


class CODEFAdapter(BaseDatasetAdapter):
    """Adapter for CODEF Dynamic Cloud-Edge Resource Demand Dataset."""

    def __init__(self, raw_data_dir: str = r"ml\data\raw\CODEF\HEU-101092696-CODECO-CODEF"):
        super().__init__(raw_data_dir)

    def discover_files(self) -> List[str]:
        """Recursively discovers all CSV files in the CODEF nested directory."""
        pattern = os.path.join(self.raw_data_dir, "**", "*.csv")
        return glob.glob(pattern, recursive=True)

    def discover_all(self) -> Dict[str, List[str]]:
        """Discovers all files including CSVs, TXT logs, and README."""
        all_files = glob.glob(os.path.join(self.raw_data_dir, "**", "*"), recursive=True)
        return {
            "csv": [f for f in all_files if f.lower().endswith(".csv")],
            "txt": [f for f in all_files if f.lower().endswith(".txt")],
            "md": [f for f in all_files if f.lower().endswith(".md")],
        }

    @staticmethod
    def parse_cpu_percentage(val: Any) -> Optional[float]:
        """Parses percentage strings like '22.9%' or '1.68%' to float."""
        if pd.isna(val):
            return None
        s = str(val).strip().rstrip("%")
        try:
            return float(s)
        except ValueError:
            return None

    @staticmethod
    def parse_ram_to_gib(val: Any) -> Optional[float]:
        """
        Parses memory strings like '1.04 GiB', '891 MiB', '1024 B' into float GiB.
        Preserves measurement scale accurately according to standard binary prefixes.
        """
        if pd.isna(val):
            return None
        s = str(val).strip()
        m = re.match(r"^([0-9.]+)\s*([A-Za-z]+)$", s)
        if not m:
            try:
                return float(s)
            except ValueError:
                return None
        num, unit = float(m.group(1)), m.group(2).lower()
        if unit in ["gib", "gb"]:
            return num
        elif unit in ["mib", "mb"]:
            return num / 1024.0
        elif unit in ["kib", "kb"]:
            return num / (1024.0 * 1024.0)
        elif unit in ["b", "bytes"]:
            return num / (1024.0 ** 3)
        return num

    def inspect(self) -> Dict[str, Any]:
        """Inspects all CODEF experiments and documents structure, units, and intervals."""
        discovered = self.discover_all()
        csv_files = discovered["csv"]

        exp_stats = {}
        for exp in ["Experiment_1", "Experiment_2", "Experiment_3"]:
            exp_csvs = [f for f in csv_files if exp in f]
            cpu_csvs = [f for f in exp_csvs if os.sep + "CPU" + os.sep in f]
            ram_csvs = [f for f in exp_csvs if os.sep + "RAM" + os.sep in f]
            
            # Determine sampling intervals from a sample of files
            sample_intervals = []
            for f in exp_csvs[:10]:
                df = pd.read_csv(f, nrows=50)
                if "Time" in df.columns:
                    ts = pd.to_datetime(df["Time"])
                    diffs = ts.diff().dropna()
                    if len(diffs) > 0:
                        sample_intervals.append(float(diffs.mode().iloc[0].total_seconds()))

            exp_stats[exp] = {
                "total_csvs": len(exp_csvs),
                "cpu_csvs": len(cpu_csvs),
                "ram_csvs": len(ram_csvs),
                "observed_sampling_intervals_sec": sorted(list(set(sample_intervals)))
            }

        return {
            "dataset_name": "CODEF-Resources",
            "total_files_discovered": len(csv_files) + len(discovered["txt"]) + len(discovered["md"]),
            "csv_files_total": len(csv_files),
            "txt_files_total": len(discovered["txt"]),
            "md_files_total": len(discovered["md"]),
            "experiments": exp_stats,
            "units": {
                "cpu": "percentage [0-100] parsed from string",
                "ram": "GiB (Gibibytes) normalized from GiB, MiB, B string representations"
            }
        }

    def load_experiment_1(self) -> pd.DataFrame:
        """
        Loads and pairs Experiment 1 files (Mixed Workloads, Vanilla K8s, Calico/Flannel).
        Sampling interval: predominantly 30 seconds.
        """
        exp_dir = os.path.join(self.raw_data_dir, "Experiment_1")
        cpu_files = glob.glob(os.path.join(exp_dir, "CPU", "*.csv"))
        ram_files = glob.glob(os.path.join(exp_dir, "RAM", "*.csv"))

        def get_pair_key(fname: str) -> str:
            name = os.path.basename(fname).replace(".csv", "")
            is_idle = "- idle" in name.lower()
            clean = name.replace(" - idle", "").replace("- idle", "")
            key = re.sub(r"\b(cpu|ram)\b", "METRIC", clean, flags=re.IGNORECASE)
            return key + (" - idle" if is_idle else "")

        ram_dict = {get_pair_key(f): f for f in ram_files}
        records = []

        for cpu_f in cpu_files:
            key = get_pair_key(cpu_f)
            fname = os.path.basename(cpu_f)
            is_idle = "- idle" in fname.lower()
            cni = "calico" if "calico" in fname.lower() else ("flannel" if "flannel" in fname.lower() else "k8s")
            
            df_cpu = pd.read_csv(cpu_f)
            if "Time" not in df_cpu.columns:
                continue
            df_cpu["timestamp"] = pd.to_datetime(df_cpu["Time"])
            interval = self.calculate_sampling_interval(df_cpu)

            # Check if matching RAM file exists
            if key in ram_dict:
                df_ram = pd.read_csv(ram_dict[key])
                df_ram["timestamp"] = pd.to_datetime(df_ram["Time"])
                merged = pd.merge(df_cpu, df_ram, on="timestamp", how="inner", suffixes=("_cpu", "_ram"))
            else:
                merged = df_cpu.copy()
                merged["Used"] = None
                merged["Free"] = None

            # Parse CPU
            cpu_val = None
            idle_val = None
            if "Busy User" in merged.columns:
                merged["cpu_utilization_pct"] = merged["Busy User"].apply(self.parse_cpu_percentage)
            elif "Idle" in merged.columns:
                merged["cpu_idle_pct"] = merged["Idle"].apply(self.parse_cpu_percentage)
                merged["cpu_utilization_pct"] = 100.0 - merged["cpu_idle_pct"]

            # Parse RAM
            if "Used" in merged.columns:
                merged["mem_used_gib"] = merged["Used"].apply(self.parse_ram_to_gib)
            if "Free" in merged.columns:
                merged["mem_free_gib"] = merged["Free"].apply(self.parse_ram_to_gib)

            merged["experiment"] = "Experiment_1"
            merged["worker_id"] = "worker-1"
            merged["cni"] = cni
            merged["workload_type"] = "idle" if is_idle else ("stress_ng" if "stress" in fname.lower() else "pod_scaling")
            merged["is_idle"] = is_idle
            merged["sampling_interval_sec"] = interval if interval > 0 else 30.0
            merged["run_id"] = fname.replace(".csv", "")

            keep_cols = ["timestamp", "experiment", "worker_id", "cni", "workload_type",
                         "is_idle", "cpu_utilization_pct", "mem_used_gib", "sampling_interval_sec", "run_id"]
            avail_cols = [c for c in keep_cols if c in merged.columns]
            records.append(merged[avail_cols])

        if not records:
            return pd.DataFrame()
        combined = pd.concat(records, ignore_index=True)
        return self.downcast_numeric(combined.sort_values(["run_id", "timestamp"]).reset_index(drop=True))

    def load_experiment_2(self) -> pd.DataFrame:
        """
        Loads and pairs Experiment 2 files (Two-Stage Workloads, K3s).
        Sampling interval: 5 seconds.
        """
        exp_dir = os.path.join(self.raw_data_dir, "Experiment_2")
        cpu_files = glob.glob(os.path.join(exp_dir, "CPU", "*.csv"))
        ram_files = glob.glob(os.path.join(exp_dir, "RAM", "*.csv"))

        # Map by starting timestamp
        ram_starts = {}
        for rf in ram_files:
            try:
                head = pd.read_csv(rf, nrows=1)
                if "Time" in head.columns:
                    ram_starts[str(head["Time"].iloc[0])] = rf
            except Exception:
                pass

        records = []
        for cf in cpu_files:
            try:
                df_cpu = pd.read_csv(cf)
                if "Time" not in df_cpu.columns:
                    continue
                start_time = str(df_cpu["Time"].iloc[0])
                df_cpu["timestamp"] = pd.to_datetime(df_cpu["Time"])
                interval = self.calculate_sampling_interval(df_cpu)

                if start_time in ram_starts:
                    df_ram = pd.read_csv(ram_starts[start_time])
                    df_ram["timestamp"] = pd.to_datetime(df_ram["Time"])
                    merged = pd.merge(df_cpu, df_ram, on="timestamp", how="inner", suffixes=("_cpu", "_ram"))
                else:
                    merged = df_cpu.copy()
                    merged["Used"] = None

                if "Busy User" in merged.columns:
                    merged["cpu_utilization_pct"] = merged["Busy User"].apply(self.parse_cpu_percentage)
                if "Used" in merged.columns:
                    merged["mem_used_gib"] = merged["Used"].apply(self.parse_ram_to_gib)

                fname = os.path.basename(cf)
                merged["experiment"] = "Experiment_2"
                merged["worker_id"] = "k3s_worker"
                merged["cni"] = "flannel"
                merged["workload_type"] = "two_stage_mixed"
                merged["is_idle"] = False
                merged["sampling_interval_sec"] = interval if interval > 0 else 5.0
                merged["run_id"] = fname.replace(".csv", "")

                keep_cols = ["timestamp", "experiment", "worker_id", "cni", "workload_type",
                             "is_idle", "cpu_utilization_pct", "mem_used_gib", "sampling_interval_sec", "run_id"]
                avail_cols = [c for c in keep_cols if c in merged.columns]
                records.append(merged[avail_cols])
            except Exception:
                pass

        if not records:
            return pd.DataFrame()
        combined = pd.concat(records, ignore_index=True)
        return self.downcast_numeric(combined.sort_values(["run_id", "timestamp"]).reset_index(drop=True))

    def load_experiment_3(self) -> pd.DataFrame:
        """
        Loads and pairs Experiment 3 files (Dynamic Workload Profiles: stable-low, brief-high, long-medium).
        Sampling interval: 5 seconds.
        """
        exp_dir = os.path.join(self.raw_data_dir, "Experiment_3")
        cpu_files = glob.glob(os.path.join(exp_dir, "CPU", "*.csv"))
        ram_files = glob.glob(os.path.join(exp_dir, "RAM", "*.csv"))

        ram_starts = {}
        for rf in ram_files:
            try:
                head = pd.read_csv(rf, nrows=1)
                if "Time" in head.columns:
                    ram_starts[str(head["Time"].iloc[0])] = rf
            except Exception:
                pass

        records = []
        for cf in cpu_files:
            try:
                df_cpu = pd.read_csv(cf)
                if "Time" not in df_cpu.columns:
                    continue
                start_time = str(df_cpu["Time"].iloc[0])
                df_cpu["timestamp"] = pd.to_datetime(df_cpu["Time"])
                interval = self.calculate_sampling_interval(df_cpu)

                if start_time in ram_starts:
                    df_ram = pd.read_csv(ram_starts[start_time])
                    df_ram["timestamp"] = pd.to_datetime(df_ram["Time"])
                    merged = pd.merge(df_cpu, df_ram, on="timestamp", how="inner", suffixes=("_cpu", "_ram"))
                else:
                    merged = df_cpu.copy()
                    merged["Used"] = None

                if "Busy User" in merged.columns:
                    merged["cpu_utilization_pct"] = merged["Busy User"].apply(self.parse_cpu_percentage)
                if "Used" in merged.columns:
                    merged["mem_used_gib"] = merged["Used"].apply(self.parse_ram_to_gib)

                fname = os.path.basename(cf)
                is_jbf = "joinbyfield" in fname.lower()
                merged["experiment"] = "Experiment_3"
                merged["worker_id"] = "cloud_edge_worker"
                merged["cni"] = "calico"
                merged["workload_type"] = "dynamic_joinbyfield" if is_jbf else "dynamic_profiles"
                merged["is_idle"] = False
                merged["sampling_interval_sec"] = interval if interval > 0 else 5.0
                merged["run_id"] = fname.replace(".csv", "")

                keep_cols = ["timestamp", "experiment", "worker_id", "cni", "workload_type",
                             "is_idle", "cpu_utilization_pct", "mem_used_gib", "sampling_interval_sec", "run_id"]
                avail_cols = [c for c in keep_cols if c in merged.columns]
                records.append(merged[avail_cols])
            except Exception:
                pass

        if not records:
            return pd.DataFrame()
        combined = pd.concat(records, ignore_index=True)
        return self.downcast_numeric(combined.sort_values(["run_id", "timestamp"]).reset_index(drop=True))

    def load_and_clean(self) -> Dict[str, pd.DataFrame]:
        """Loads and cleans all 3 CODEF experiments."""
        exp1 = self.load_experiment_1()
        exp2 = self.load_experiment_2()
        exp3 = self.load_experiment_3()
        combined = pd.concat([exp1, exp2, exp3], ignore_index=True)
        return {
            "Experiment_1": exp1,
            "Experiment_2": exp2,
            "Experiment_3": exp3,
            "all_experiments": combined
        }

    def save_processed(self, output_dir: str = r"ml\data\processed\CODEF") -> Dict[str, str]:
        """Saves cleaned CODEF experiments into ml/data/processed/CODEF/."""
        os.makedirs(output_dir, exist_ok=True)
        cleaned_dict = self.load_and_clean()
        saved = {}
        for key, df in cleaned_dict.items():
            csv_path = os.path.join(output_dir, f"{key.lower()}_cleaned.csv")
            parquet_path = os.path.join(output_dir, f"{key.lower()}_cleaned.parquet")
            df.to_csv(csv_path, index=False)
            try:
                df.to_parquet(parquet_path, index=False)
            except Exception:
                pass
            saved[key] = csv_path
        return saved

