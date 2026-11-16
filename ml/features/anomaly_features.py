"""
Anomaly Detection Feature Engineering for GreenOps ML Module.
Builds verified KPI features and leakage-free trailing statistical features
with strict node-boundary and timestamp-gap isolation.
"""

from typing import List, Optional
import numpy as np
import pandas as pd


class AnomalyFeatureBuilder:
    """
    Deterministic feature builder for Isolation Forest anomaly detection.
    Ensures identical feature definitions across training, evaluation, and inference.
    """

    REQUIRED_INPUT_COLS: List[str] = [
        "timestamp",
        "node_id",
        "cpu_utilization_pct",
        "mem_available_gb",
        "disk_io_wait",
        "net_in_mbps",
    ]

    RAW_KPI_COLS: List[str] = [
        "cpu_utilization_pct",
        "mem_available_gb",
        "disk_io_wait",
        "net_in_mbps",
    ]

    FEATURE_COLS: List[str] = [
        "cpu_utilization_pct",
        "mem_available_gb",
        "disk_io_wait",
        "net_in_mbps",
        "cpu_utilization_pct_dev30",
        "cpu_utilization_pct_diff1",
        "cpu_utilization_pct_roll_std5",
        "mem_available_gb_dev30",
        "mem_available_gb_diff1",
        "mem_available_gb_diff5",
        "disk_io_wait_dev30",
        "disk_io_wait_roll_std5",
        "net_in_mbps_dev30",
        "net_in_mbps_diff1",
        "net_in_mbps_roll_std5",
    ]

    def __init__(self, max_gap_seconds: float = 180.0, baseline_window: int = 30, short_window: int = 5):
        self.max_gap_seconds = max_gap_seconds
        self.baseline_window = baseline_window
        self.short_window = short_window

    def validate_input(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Validates schema, timestamps, data types, and physical bounds.
        Raises ValueError on missing columns, invalid timestamps, NaNs, or invalid measurements.
        """
        if not isinstance(df, pd.DataFrame):
            raise ValueError("Input must be a pandas DataFrame.")
        if df.empty:
            raise ValueError("Input DataFrame is empty.")

        missing = [c for c in self.REQUIRED_INPUT_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing required input columns: {missing}")

        validated = df.copy()

        # Validate timestamps
        try:
            validated["timestamp"] = pd.to_datetime(validated["timestamp"], errors="raise")
        except Exception as exc:
            raise ValueError(f"Invalid timestamp format encountered: {exc}") from exc

        if validated["timestamp"].isna().any():
            raise ValueError("Input contains NaT/null timestamps.")

        if validated["node_id"].isna().any() or (validated["node_id"].astype(str).str.strip() == "").any():
            raise ValueError("Input contains missing or empty node_id values.")

        # Validate numeric KPIs and physical bounds
        for col in self.RAW_KPI_COLS:
            try:
                validated[col] = pd.to_numeric(validated[col], errors="raise").astype(np.float32)
            except Exception as exc:
                raise ValueError(f"Column '{col}' contains non-numeric values: {exc}") from exc

            if not np.isfinite(validated[col]).all():
                raise ValueError(f"Column '{col}' contains NaN or infinite values.")

            if (validated[col] < 0.0).any():
                raise ValueError(f"Column '{col}' contains physically invalid negative values (< 0).")

        if (validated["cpu_utilization_pct"] > 100.0).any():
            raise ValueError("Column 'cpu_utilization_pct' contains values > 100%.")

        return validated

    def transform(
        self,
        df: pd.DataFrame,
        dropna_warmup: bool = False,
        preserve_input_order: bool = True,
    ) -> pd.DataFrame:
        """
        Computes verified KPI and strictly backward-looking rolling/deviation features.

        Args:
            df: Input DataFrame containing REQUIRED_INPUT_COLS.
            dropna_warmup: If True, drops initial warm-up rows per segment where full
                           history is unavailable (used during training).
            preserve_input_order: If True, restores original row order after
                                  chronological per-node feature computation.
        """
        validated = self.validate_input(df)
        validated["_orig_pos"] = np.arange(len(validated))

        node_frames = []
        for _, grp in validated.groupby("node_id", sort=False):
            g = grp.sort_values("timestamp").reset_index(drop=True)

            # Segment isolation across large timestamp gaps
            dt = g["timestamp"].diff().dt.total_seconds()
            seg = (dt > self.max_gap_seconds).cumsum()

            # Compute trailing features per contiguous segment (strictly backward-looking)
            for col in self.RAW_KPI_COLS:
                s_grp = g.groupby(seg)[col]
                rm_base = (
                    s_grp.rolling(self.baseline_window, min_periods=1)
                    .mean()
                    .reset_index(level=0, drop=True)
                    .shift(1)
                )
                # Reset shifted value at segment boundaries
                is_seg_start = seg.diff().fillna(1) != 0
                rm_base = rm_base.mask(is_seg_start)

                dev_col = f"{col}_dev30"
                g[dev_col] = (g[col] - rm_base).astype(np.float32)

                if col in ("cpu_utilization_pct", "mem_available_gb", "net_in_mbps"):
                    g[f"{col}_diff1"] = s_grp.diff(1).astype(np.float32)

                if col == "mem_available_gb":
                    g[f"{col}_diff5"] = s_grp.diff(5).astype(np.float32)

                if col in ("cpu_utilization_pct", "disk_io_wait", "net_in_mbps"):
                    rs_short = (
                        s_grp.rolling(self.short_window, min_periods=1)
                        .std()
                        .reset_index(level=0, drop=True)
                        .fillna(0.0)
                    )
                    g[f"{col}_roll_std5"] = rs_short.astype(np.float32)

            node_frames.append(g)

        out = pd.concat(node_frames, ignore_index=True)

        if dropna_warmup:
            out = out.dropna(subset=self.FEATURE_COLS).reset_index(drop=True)
        else:
            # At cold-start / gap start rows during inference, fill missing diffs/devs with 0.0
            for c in self.FEATURE_COLS:
                if c not in self.RAW_KPI_COLS:
                    out[c] = out[c].fillna(0.0).astype(np.float32)

        if preserve_input_order:
            out = out.sort_values("_orig_pos").reset_index(drop=True)
        else:
            out = out.sort_values(["node_id", "timestamp"]).reset_index(drop=True)

        out = out.drop(columns=["_orig_pos"])
        return out

