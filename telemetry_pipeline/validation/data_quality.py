"""Data Quality & Validation Engine for GreenOps Telemetry Pipeline."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import DataQualityThresholds

logger = logging.getLogger("greenops.telemetry_pipeline.validation.data_quality")


@dataclass
class DataQualityReport:
    """Comprehensive data quality evaluation report for an audited telemetry batch."""

    total_records: int = 0
    duplicate_records_count: int = 0
    impossible_values_count: int = 0
    sampling_gaps_count: int = 0
    quality_score: float = 1.0  # 0.0 (unusable) to 1.0 (pristine)
    null_rates_percent: Dict[str, float] = field(default_factory=dict)
    issues: List[Dict[str, Any]] = field(default_factory=list)
    generated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict[str, Any]:
        """Serialize data quality report to JSON-serializable dictionary."""
        return {
            "total_records": self.total_records,
            "duplicate_records_count": self.duplicate_records_count,
            "impossible_values_count": self.impossible_values_count,
            "sampling_gaps_count": self.sampling_gaps_count,
            "quality_score": round(self.quality_score, 4),
            "null_rates_percent": {k: round(v, 2) for k, v in self.null_rates_percent.items()},
            "issues_count": len(self.issues),
            "generated_at": self.generated_at.isoformat(),
        }


class DataQualityEngine:
    """Evaluates, scores, and cleans telemetry batches for data quality defects."""

    PERCENTAGE_COLUMNS = [
        "cpu_utilization_percent",
        "memory_utilization_percent",
        "disk_utilization_percent",
        "swap_utilization_percent",
    ]

    NON_NEGATIVE_COLUMNS = [
        "cpu_physical_cores",
        "cpu_logical_cores",
        "cpu_frequency_mhz",
        "memory_total_bytes",
        "memory_used_bytes",
        "memory_available_bytes",
        "swap_total_bytes",
        "swap_used_bytes",
        "disk_total_bytes",
        "disk_used_bytes",
        "disk_free_bytes",
        "disk_read_bytes_per_sec",
        "disk_write_bytes_per_sec",
        "disk_read_ops",
        "disk_write_ops",
        "network_download_bytes_per_sec",
        "network_upload_bytes_per_sec",
        "network_in_bytes",
        "network_out_bytes",
        "network_packets_received",
        "network_packets_sent",
        "network_errors_in",
        "network_errors_out",
        "network_dropped_in",
        "network_dropped_out",
        "system_uptime_seconds",
    ]

    def __init__(self, thresholds: Optional[DataQualityThresholds] = None) -> None:
        self.thresholds = thresholds or DataQualityThresholds()

    def audit(self, df: pd.DataFrame) -> DataQualityReport:
        """Perform non-destructive quality audit on normalized telemetry DataFrame."""
        report = DataQualityReport(total_records=len(df))
        if df.empty:
            return report

        # 1. Null Rates Analysis
        null_counts = df.isna().sum()
        for col in df.columns:
            rate = (null_counts[col] / len(df)) * 100.0
            report.null_rates_percent[col] = float(rate)

        # 2. Duplicate Detection (resource_id + timestamp_utc)
        dup_subset = [c for c in ["resource_id", "timestamp_utc"] if c in df.columns]
        if dup_subset:
            dup_mask = df.duplicated(subset=dup_subset, keep=False)
            report.duplicate_records_count = int(dup_mask.sum())
            if report.duplicate_records_count > 0:
                report.issues.append({
                    "category": "DUPLICATES",
                    "description": f"Found {report.duplicate_records_count} duplicate timestamp records for same resource.",
                    "count": report.duplicate_records_count,
                })

        # 3. Impossible Value Detection
        impossible_count = 0
        for col in self.PERCENTAGE_COLUMNS:
            if col in df.columns:
                series = pd.to_numeric(df[col], errors="coerce")
                bad_mask = (series < self.thresholds.cpu_min_percent) | (series > self.thresholds.cpu_max_percent)
                cnt = int(bad_mask.sum())
                if cnt > 0:
                    impossible_count += cnt
                    report.issues.append({
                        "category": "IMPOSSIBLE_PERCENTAGE",
                        "column": col,
                        "description": f"{cnt} values outside [0, 100]%",
                        "count": cnt,
                    })

        for col in self.NON_NEGATIVE_COLUMNS:
            if col in df.columns:
                series = pd.to_numeric(df[col], errors="coerce")
                bad_mask = series < 0
                cnt = int(bad_mask.sum())
                if cnt > 0:
                    impossible_count += cnt
                    report.issues.append({
                        "category": "NEGATIVE_COUNTER",
                        "column": col,
                        "description": f"{cnt} negative values found in unsigned metric",
                        "count": cnt,
                    })

        # Network ceiling check
        for net_col in ["network_download_bytes_per_sec", "network_upload_bytes_per_sec"]:
            if net_col in df.columns:
                series = pd.to_numeric(df[net_col], errors="coerce")
                over_ceiling = series > self.thresholds.max_network_throughput_bps
                cnt = int(over_ceiling.sum())
                if cnt > 0:
                    impossible_count += cnt
                    report.issues.append({
                        "category": "NETWORK_THROUGHPUT_CEILING",
                        "column": net_col,
                        "description": f"{cnt} values exceeded physical ceiling {self.thresholds.max_network_throughput_bps} bps",
                        "count": cnt,
                    })

        report.impossible_values_count = impossible_count

        # 4. Sampling Gap Detection
        if "timestamp_utc" in df.columns and "resource_id" in df.columns and len(df) > 1:
            gaps_count = 0
            for _, group in df.groupby("resource_id"):
                ts_sorted = pd.to_datetime(group["timestamp_utc"]).sort_values()
                deltas = ts_sorted.diff().dt.total_seconds().dropna()
                gaps = deltas[deltas > self.thresholds.max_sampling_gap_seconds]
                gaps_count += len(gaps)

            report.sampling_gaps_count = gaps_count
            if gaps_count > 0:
                report.issues.append({
                    "category": "SAMPLING_GAPS",
                    "description": f"Detected {gaps_count} gaps greater than {self.thresholds.max_sampling_gap_seconds}s.",
                    "count": gaps_count,
                })

        # 5. Composite Quality Score
        penalty = 0.0
        if len(df) > 0:
            penalty += (report.duplicate_records_count / len(df)) * 0.35
            penalty += (report.impossible_values_count / (len(df) * max(1, len(df.columns)))) * 0.40
            penalty += min(0.25, (report.sampling_gaps_count * 0.05))

        report.quality_score = float(max(0.0, min(1.0, 1.0 - penalty)))
        return report

    def clean(
        self,
        df: pd.DataFrame,
        *,
        deduplicate: bool = True,
        mask_impossible: bool = True,
        keep_duplicate: str = "last",
    ) -> Tuple[pd.DataFrame, DataQualityReport]:
        """Clean and rectify telemetry data according to quality standards."""
        if df.empty:
            return df.copy(), DataQualityReport(total_records=0)

        cleaned = df.copy()

        # 1. Mask impossible percentages as np.nan
        if mask_impossible:
            for col in self.PERCENTAGE_COLUMNS:
                if col in cleaned.columns:
                    cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                    cleaned.loc[
                        (cleaned[col] < self.thresholds.cpu_min_percent)
                        | (cleaned[col] > self.thresholds.cpu_max_percent),
                        col,
                    ] = np.nan

            for col in self.NON_NEGATIVE_COLUMNS:
                if col in cleaned.columns:
                    cleaned[col] = pd.to_numeric(cleaned[col], errors="coerce")
                    cleaned.loc[cleaned[col] < 0, col] = np.nan

        # 2. Deduplicate
        if deduplicate:
            dup_subset = [c for c in ["resource_id", "timestamp_utc"] if c in cleaned.columns]
            if dup_subset:
                cleaned = cleaned.drop_duplicates(subset=dup_subset, keep=keep_duplicate).reset_index(drop=True)

        report = self.audit(cleaned)
        return cleaned, report
