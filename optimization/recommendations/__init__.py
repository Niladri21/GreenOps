"""GreenOps Optimization Recommendation Engine (`optimization.recommendations`).

Analyses infrastructure utilization telemetry, historical metrics, ML anomaly
detection outputs, and ML capacity forecasts to generate explainable,
human-approved optimization recommendations.
"""

from .consolidation import summarize_consolidation_candidates
from .engine import (
    APPROVAL_PENDING,
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    REC_ANOMALY_DETECTED,
    REC_CAPACITY_IMBALANCE,
    REC_HIGH_CPU_UTILIZATION,
    REC_HIGH_DISK_UTILIZATION,
    REC_HIGH_MEMORY_UTILIZATION,
    REC_LOW_NETWORK_ACTIVITY,
    REC_MEMORY_OVERPROVISIONED,
    REC_PREDICTED_CAPACITY_PRESSURE,
    REC_PREDICTED_MEMORY_PRESSURE,
    REC_UNDERUTILIZED_SERVER,
    REC_WORKLOAD_CONSOLIDATION_CANDIDATE,
    RecommendationEngine,
    RecommendationOutput,
    RecommendationThresholds,
    RecommendationValidationError,
    generate_recommendations,
    validate_server_metrics,
)
from .rightsizing import estimate_rightsizing_scenario_savings
from .scheduling import evaluate_sustained_low_network_activity
from .underutilization import check_underutilized_cpu

__all__ = [
    "APPROVAL_PENDING",
    "PRIORITY_HIGH",
    "PRIORITY_LOW",
    "PRIORITY_MEDIUM",
    "REC_ANOMALY_DETECTED",
    "REC_CAPACITY_IMBALANCE",
    "REC_HIGH_CPU_UTILIZATION",
    "REC_HIGH_DISK_UTILIZATION",
    "REC_HIGH_MEMORY_UTILIZATION",
    "REC_LOW_NETWORK_ACTIVITY",
    "REC_MEMORY_OVERPROVISIONED",
    "REC_PREDICTED_CAPACITY_PRESSURE",
    "REC_PREDICTED_MEMORY_PRESSURE",
    "REC_UNDERUTILIZED_SERVER",
    "REC_WORKLOAD_CONSOLIDATION_CANDIDATE",
    "RecommendationEngine",
    "RecommendationOutput",
    "RecommendationThresholds",
    "RecommendationValidationError",
    "check_underutilized_cpu",
    "estimate_rightsizing_scenario_savings",
    "evaluate_sustained_low_network_activity",
    "generate_recommendations",
    "summarize_consolidation_candidates",
    "validate_server_metrics",
]
