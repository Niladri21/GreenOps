"""GreenOps ML Engine - Intelligent Infrastructure Optimization.

Generates actionable, explainable optimization recommendations for CPU,
Memory, Disk, Network, and Energy without modifying system state or
executing unauthorized system commands.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import OptimizationConfig, RecommendationCategory
from ml_engine.energy.energy_estimator import PowerReading
from ml_engine.forecasting.base import ForecastResult


@dataclass
class OptimizationRecommendation:
    """Represents an actionable infrastructure optimization recommendation."""

    resource_id: str
    category: RecommendationCategory
    problem_detected: str
    supporting_telemetry: Dict[str, Any]
    suggested_action: str
    expected_benefit: str
    confidence_score: float
    priority: str  # "low", "medium", "high", "critical"
    recommendation_id: str = field(default_factory=lambda: f"rec-{str(uuid.uuid4())[:8]}")
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    requires_authorization: bool = True

    def to_dict(self) -> Dict[str, Any]:
        """Convert recommendation to dictionary."""
        return {
            "recommendation_id": self.recommendation_id,
            "timestamp": self.timestamp.isoformat(),
            "resource_id": self.resource_id,
            "category": self.category.value,
            "priority": self.priority,
            "problem_detected": self.problem_detected,
            "supporting_telemetry": self.supporting_telemetry,
            "suggested_action": self.suggested_action,
            "expected_benefit": self.expected_benefit,
            "confidence_score": round(self.confidence_score, 4),
            "requires_authorization": self.requires_authorization,
        }


class RecommendationEngine:
    """Analyzes telemetry, forecasts, and energy consumption to generate recommendations."""

    def __init__(self, config: Optional[OptimizationConfig] = None):
        self.config = config or OptimizationConfig()

    def generate_recommendations(
        self,
        telemetry_df: pd.DataFrame,
        forecasts: Optional[Dict[str, ForecastResult]] = None,
        power_readings: Optional[List[PowerReading]] = None,
        resource_id: str = "host",
    ) -> List[OptimizationRecommendation]:
        """Analyze infrastructure metrics and generate prioritized recommendations.

        Adheres strictly to advisory mode: creates recommendations with full
        evidence without making unconfirmed system alterations.
        """
        recs: List[OptimizationRecommendation] = []
        forecasts = forecasts or {}

        # 1. CPU Recommendations
        cpu_col = next((c for c in ["cpu_percent", "cpu_utilization"] if c in telemetry_df.columns), None)
        if cpu_col and not telemetry_df[cpu_col].empty:
            cpu_series = telemetry_df[cpu_col].dropna()
            mean_cpu = float(cpu_series.mean())
            max_cpu = float(cpu_series.max())

            # Underutilized CPU check
            if mean_cpu < self.config.underutilized_cpu_threshold and len(cpu_series) >= 5:
                recs.append(
                    OptimizationRecommendation(
                        resource_id=resource_id,
                        category=RecommendationCategory.CPU,
                        priority="low",
                        problem_detected=f"Consistently low CPU utilization (avg {mean_cpu:.1f}%, max {max_cpu:.1f}%)",
                        supporting_telemetry={
                            "average_cpu_pct": round(mean_cpu, 2),
                            "max_cpu_pct": round(max_cpu, 2),
                            "sample_count": len(cpu_series),
                        },
                        suggested_action="Downsize instance vCPU allocation or consolidate low-load workloads.",
                        expected_benefit="Reduces idle hardware cost and lowers datacenter power overhead.",
                        confidence_score=0.88,
                    )
                )

            # High CPU Bottleneck check
            cpu_forecast = forecasts.get("cpu_percent") or forecasts.get("cpu_utilization")
            projected_peak = max(cpu_forecast.predictions) if cpu_forecast and cpu_forecast.predictions else max_cpu
            if projected_peak > self.config.overutilized_cpu_threshold:
                recs.append(
                    OptimizationRecommendation(
                        resource_id=resource_id,
                        category=RecommendationCategory.CPU,
                        priority="high",
                        problem_detected=f"Approaching CPU saturation limit (peak projected: {projected_peak:.1f}%)",
                        supporting_telemetry={
                            "current_cpu_pct": round(float(cpu_series.iloc[-1]), 2),
                            "projected_peak_pct": round(projected_peak, 2),
                            "threshold_pct": self.config.overutilized_cpu_threshold,
                        },
                        suggested_action="Scale out worker replicas or upgrade compute instance capacity.",
                        expected_benefit="Prevents service latency degradation and compute throttling.",
                        confidence_score=0.92,
                    )
                )

        # 2. Memory Recommendations
        mem_col = next((c for c in ["memory_percent", "memory_utilization"] if c in telemetry_df.columns), None)
        if mem_col and not telemetry_df[mem_col].empty:
            mem_series = telemetry_df[mem_col].dropna()
            current_mem = float(mem_series.iloc[-1])
            mem_forecast = forecasts.get("memory_percent") or forecasts.get("memory_utilization")
            projected_mem = max(mem_forecast.predictions) if mem_forecast and mem_forecast.predictions else current_mem

            if projected_mem > self.config.memory_risk_threshold:
                recs.append(
                    OptimizationRecommendation(
                        resource_id=resource_id,
                        category=RecommendationCategory.MEMORY,
                        priority="critical" if projected_mem > 95.0 else "high",
                        problem_detected=f"Sustained high memory pressure (projected {projected_mem:.1f}%)",
                        supporting_telemetry={
                            "current_memory_pct": round(current_mem, 2),
                            "projected_peak_pct": round(projected_mem, 2),
                            "risk_threshold": self.config.memory_risk_threshold,
                        },
                        suggested_action="Profile application memory footprints for leaks or expand RAM quota.",
                        expected_benefit="Eliminates risk of Linux OOM killer terminating vital production processes.",
                        confidence_score=0.94,
                    )
                )

        # 3. Disk Recommendations
        disk_col = next((c for c in ["disk_percent", "disk_utilization"] if c in telemetry_df.columns), None)
        if disk_col and not telemetry_df[disk_col].empty:
            disk_series = telemetry_df[disk_col].dropna()
            current_disk = float(disk_series.iloc[-1])
            if current_disk > self.config.disk_critical_threshold:
                recs.append(
                    OptimizationRecommendation(
                        resource_id=resource_id,
                        category=RecommendationCategory.DISK,
                        priority="critical",
                        problem_detected=f"Critical storage capacity utilization ({current_disk:.1f}%)",
                        supporting_telemetry={
                            "current_disk_pct": round(current_disk, 2),
                            "critical_threshold": self.config.disk_critical_threshold,
                        },
                        suggested_action="Purge expired temporary files, rotate system logs, or expand volume capacity.",
                        expected_benefit="Prevents filesystem write failures and database transaction rollbacks.",
                        confidence_score=0.96,
                    )
                )

        # 4. Energy Efficiency Recommendations
        if power_readings and cpu_col and not telemetry_df[cpu_col].empty:
            avg_power = float(np.mean([p.power_watts for p in power_readings]))
            avg_cpu = float(telemetry_df[cpu_col].mean())

            # Inefficiency: High power draw with minimal compute output
            if avg_power > 120.0 and avg_cpu < 20.0:
                recs.append(
                    OptimizationRecommendation(
                        resource_id=resource_id,
                        category=RecommendationCategory.ENERGY,
                        priority="medium",
                        problem_detected=f"High baseline power consumption ({avg_power:.1f}W) relative to low CPU load ({avg_cpu:.1f}%)",
                        supporting_telemetry={
                            "average_power_watts": round(avg_power, 2),
                            "average_cpu_pct": round(avg_cpu, 2),
                            "estimated_daily_kwh": round((avg_power * 24.0) / 1000.0, 3),
                        },
                        suggested_action="Enable CPU dynamic frequency scaling (C-states/P-states) or schedule batch workloads during green energy windows.",
                        expected_benefit="Reduces continuous energy waste and lowers carbon footprint.",
                        confidence_score=0.85,
                    )
                )

        return recs
