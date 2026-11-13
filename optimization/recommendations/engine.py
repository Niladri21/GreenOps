"""Core rule-based Optimization Recommendation Engine (`optimization.recommendations.engine`).

Analyses server utilization telemetry, historical metrics, ML anomaly results,
and ML CPU/memory forecasts to produce explainable, human-reviewed optimization
recommendations. Integrates with the Energy Estimation Engine and Carbon
Calculator only when defensible scenario parameters are supplied.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple, Union
import uuid

from pydantic import BaseModel, ConfigDict, Field

try:
    from .rightsizing import estimate_rightsizing_scenario_savings
    from .scheduling import evaluate_sustained_low_network_activity
    from .underutilization import check_underutilized_cpu
except ImportError:
    from rightsizing import (  # type: ignore[no-redef]
        estimate_rightsizing_scenario_savings,
    )
    from scheduling import (  # type: ignore[no-redef]
        evaluate_sustained_low_network_activity,
    )
    from underutilization import check_underutilized_cpu  # type: ignore[no-redef]


# Recommendation Type Constants
REC_UNDERUTILIZED_SERVER: str = "UNDERUTILIZED_SERVER"
REC_HIGH_CPU_UTILIZATION: str = "HIGH_CPU_UTILIZATION"
REC_HIGH_MEMORY_UTILIZATION: str = "HIGH_MEMORY_UTILIZATION"
REC_HIGH_DISK_UTILIZATION: str = "HIGH_DISK_UTILIZATION"
REC_LOW_NETWORK_ACTIVITY: str = "LOW_NETWORK_ACTIVITY"
REC_ANOMALY_DETECTED: str = "ANOMALY_DETECTED"
REC_PREDICTED_CAPACITY_PRESSURE: str = "PREDICTED_CAPACITY_PRESSURE"
REC_PREDICTED_MEMORY_PRESSURE: str = "PREDICTED_MEMORY_PRESSURE"
REC_MEMORY_OVERPROVISIONED: str = "MEMORY_OVERPROVISIONED"
REC_CAPACITY_IMBALANCE: str = "CAPACITY_IMBALANCE"
REC_WORKLOAD_CONSOLIDATION_CANDIDATE: str = "WORKLOAD_CONSOLIDATION_CANDIDATE"

# Priority Constants
PRIORITY_HIGH: str = "High"
PRIORITY_MEDIUM: str = "Medium"
PRIORITY_LOW: str = "Low"

# Approval Status Constants
APPROVAL_PENDING: str = "pending_approval"


class RecommendationValidationError(ValueError):
    """Raised when server telemetry or recommendation inputs fail validation."""


@dataclass(frozen=True)
class RecommendationThresholds:
    """Configurable thresholds for the Optimization Recommendation Engine.

    Attributes:
        underutilized_cpu_threshold: CPU % below which a server is flagged as underutilized (< 10%).
        underutilized_memory_threshold: Memory % below which memory over-provisioning is considered (< 20%).
        high_cpu_threshold: CPU % above which high CPU utilization is flagged (> 90%).
        high_memory_threshold: Memory % above which high memory utilization is flagged (> 85%).
        high_disk_threshold: Disk % above which high disk utilization is flagged (> 85%).
        low_network_mbps_threshold: Combined network throughput (Mbps) below which sustained
            historical traffic is flagged as low network activity.
        min_historical_network_samples: Minimum number of historical samples required before
            Rule E (`LOW_NETWORK_ACTIVITY`) can trigger.
        predicted_cpu_threshold: Predicted CPU % above which predicted capacity pressure is flagged (> 90%).
        predicted_memory_threshold: Predicted memory % above which predicted memory pressure is flagged (> 85%).
        imbalance_delta_threshold: Minimum percentage-point difference between CPU and memory
            utilization (when one is > 80% and the other < 25%) to flag capacity imbalance.
    """

    underutilized_cpu_threshold: float = 10.0
    underutilized_memory_threshold: float = 20.0
    high_cpu_threshold: float = 90.0
    high_memory_threshold: float = 85.0
    high_disk_threshold: float = 85.0
    low_network_mbps_threshold: float = 1.0
    min_historical_network_samples: int = 3
    predicted_cpu_threshold: float = 90.0
    predicted_memory_threshold: float = 85.0
    imbalance_delta_threshold: float = 55.0

    def __post_init__(self) -> None:
        for name in (
            "underutilized_cpu_threshold",
            "underutilized_memory_threshold",
            "high_cpu_threshold",
            "high_memory_threshold",
            "high_disk_threshold",
            "predicted_cpu_threshold",
            "predicted_memory_threshold",
            "imbalance_delta_threshold",
        ):
            val = getattr(self, name)
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"{name} must be numeric.")
            if math.isnan(float(val)) or math.isinf(float(val)) or not (0.0 <= float(val) <= 100.0):
                raise ValueError(f"{name} must be between 0 and 100, got {val}.")

        if self.underutilized_cpu_threshold >= self.high_cpu_threshold:
            raise ValueError(
                "underutilized_cpu_threshold must be strictly less than high_cpu_threshold."
            )
        if self.low_network_mbps_threshold < 0.0:
            raise ValueError("low_network_mbps_threshold must be non-negative.")
        if self.min_historical_network_samples < 1:
            raise ValueError("min_historical_network_samples must be at least 1.")


class RecommendationOutput(BaseModel):
    """Structured JSON-compatible recommendation output (FastAPI-compatible)."""

    model_config = ConfigDict(extra="forbid")

    recommendation_id: str = Field(..., description="Unique UUID4 recommendation identifier.")
    server_id: str = Field(..., description="Identifier of the evaluated server.")
    recommendation_type: str = Field(..., description="Rule category identifier.")
    category: str = Field(
        default="resource_utilization",
        description="High-level category ('resource_utilization', 'infrastructure_optimization', 'predictive').",
    )
    title: str = Field(..., description="Concise summary title.")
    description: str = Field(..., description="Detailed human-readable explanation.")
    reason: str = Field(..., description="Root cause / reason for the recommendation.")
    priority: str = Field(..., description="Priority level ('High', 'Medium', 'Low').")
    severity: str = Field(..., description="Severity level ('High', 'Medium', 'Low').")
    risk_level: str = Field(
        default="Low",
        description="Operational risk level of investigating/applying the recommendation.",
    )
    confidence: str = Field(
        default="High",
        description="Confidence or evidence level ('High', 'Medium', 'Low').",
    )
    evidence: Dict[str, Any] = Field(
        ..., description="Supporting metrics, thresholds, and data provenance."
    )
    suggested_action: str = Field(
        ..., description="Actionable human-reviewed next step."
    )
    expected_impact: str = Field(
        ..., description="Expected operational or sustainability impact."
    )
    estimated_energy_saving_kwh: Optional[float] = Field(
        default=None,
        description="Scenario-estimated energy savings (kWh), or None when not defensible.",
    )
    estimated_carbon_saving_kg: Optional[float] = Field(
        default=None,
        description="Scenario-estimated carbon savings (kg CO2e), or None when not defensible.",
    )
    approval_status: str = Field(
        default=APPROVAL_PENDING,
        description="Human approval status (always 'pending_approval' on creation).",
    )
    created_at: str = Field(..., description="ISO-8601 UTC creation timestamp.")
    data_source: str = Field(
        ...,
        description="Data source classification ('measured', 'estimated', 'simulated', 'ml_prediction').",
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return self.model_dump()


def _validate_finite_float(value: Any, field_name: str) -> float:
    """Validate that `value` is a finite int or float (rejecting None, bool, NaN, inf)."""
    if value is None:
        raise RecommendationValidationError(f"Missing required metric: '{field_name}'.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecommendationValidationError(
            f"Invalid type for '{field_name}': expected int or float, got {type(value).__name__}."
        )
    fval = float(value)
    if math.isnan(fval) or math.isinf(fval):
        raise RecommendationValidationError(
            f"Invalid value for '{field_name}': must be a finite number (not NaN or infinite)."
        )
    return fval


def _validate_percentage(value: Any, field_name: str) -> float:
    """Validate that `value` is a finite percentage in [0.0, 100.0]."""
    fval = _validate_finite_float(value, field_name)
    if fval < 0.0 or fval > 100.0:
        raise RecommendationValidationError(
            f"Invalid '{field_name}' ({fval}): utilization percentage must be between 0 and 100."
        )
    return fval


def _validate_non_negative(value: Any, field_name: str) -> float:
    """Validate that `value` is a finite non-negative number (>= 0.0)."""
    fval = _validate_finite_float(value, field_name)
    if fval < 0.0:
        raise RecommendationValidationError(
            f"Invalid '{field_name}' ({fval}): value cannot be negative."
        )
    return fval


def validate_server_metrics(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate server utilization metrics and optional historical/ML fields.

    Required fields:
        - `server_id` (non-empty str)
        - `cpu_usage` (0 to 100)
        - `memory_usage` (0 to 100, or `ram_usage`)
        - `disk_usage` (0 to 100)
        - `network_upload_mbps` (>= 0)
        - `network_download_mbps` (>= 0)

    Optional fields:
        - `historical_metrics` (list of dicts with valid utilization/network values)
        - `anomaly_detection` / `ml_anomaly` (dict or bool + details)
        - `predicted_cpu_usage` / `predicted_cpu_utilization` (0 to 100)
        - `predicted_memory_usage` / `predicted_memory_utilization` / `predicted_ram_usage` (0 to 100)
        - `workload_classification` (str)
        - `data_source` (str, default `'measured'`)
        - Optional scenario hardware parameters (`idle_power_watts`, `max_power_watts`,
          `target_idle_power_watts`, `target_max_power_watts`, `duration_hours`,
          `carbon_intensity`, `region`, `energy_scope`, `pue`).
    """
    if not isinstance(payload, Mapping):
        raise RecommendationValidationError(
            f"Server metrics payload must be a mapping/dict, got {type(payload).__name__}."
        )

    raw_server_id = payload.get("server_id")
    if raw_server_id is None:
        raise RecommendationValidationError("Missing required metric: 'server_id'.")
    if not isinstance(raw_server_id, str) or not raw_server_id.strip():
        raise RecommendationValidationError(
            "Invalid 'server_id': must be a non-empty string."
        )
    server_id = raw_server_id.strip()

    cpu_usage = _validate_percentage(payload.get("cpu_usage"), "cpu_usage")
    raw_mem = (
        payload.get("memory_usage")
        if "memory_usage" in payload
        else payload.get("ram_usage")
    )
    memory_usage = _validate_percentage(raw_mem, "memory_usage")
    disk_usage = _validate_percentage(payload.get("disk_usage"), "disk_usage")
    network_upload_mbps = _validate_non_negative(
        payload.get("network_upload_mbps"), "network_upload_mbps"
    )
    network_download_mbps = _validate_non_negative(
        payload.get("network_download_mbps"), "network_download_mbps"
    )

    data_source = payload.get("data_source", "measured")
    if not isinstance(data_source, str) or not data_source.strip():
        raise RecommendationValidationError(
            "Invalid 'data_source': must be a non-empty string."
        )

    # Validate optional historical_metrics
    raw_history = payload.get("historical_metrics")
    validated_history: Optional[List[Dict[str, Any]]] = None
    if raw_history is not None:
        if not isinstance(raw_history, list):
            raise RecommendationValidationError(
                "Invalid 'historical_metrics': expected a list of metric dictionaries."
            )
        validated_history = []
        for idx, entry in enumerate(raw_history):
            if not isinstance(entry, Mapping):
                raise RecommendationValidationError(
                    f"Invalid historical_metrics[{idx}]: expected dict."
                )
            hist_item: Dict[str, Any] = {}
            if "cpu_usage" in entry and entry["cpu_usage"] is not None:
                hist_item["cpu_usage"] = _validate_percentage(
                    entry["cpu_usage"], f"historical_metrics[{idx}].cpu_usage"
                )
            if "memory_usage" in entry and entry["memory_usage"] is not None:
                hist_item["memory_usage"] = _validate_percentage(
                    entry["memory_usage"], f"historical_metrics[{idx}].memory_usage"
                )
            if "disk_usage" in entry and entry["disk_usage"] is not None:
                hist_item["disk_usage"] = _validate_percentage(
                    entry["disk_usage"], f"historical_metrics[{idx}].disk_usage"
                )
            if (
                "network_upload_mbps" in entry
                and entry["network_upload_mbps"] is not None
            ):
                hist_item["network_upload_mbps"] = _validate_non_negative(
                    entry["network_upload_mbps"],
                    f"historical_metrics[{idx}].network_upload_mbps",
                )
            if (
                "network_download_mbps" in entry
                and entry["network_download_mbps"] is not None
            ):
                hist_item["network_download_mbps"] = _validate_non_negative(
                    entry["network_download_mbps"],
                    f"historical_metrics[{idx}].network_download_mbps",
                )
            validated_history.append(hist_item)

    # Validate optional predicted CPU utilization
    raw_predicted_cpu = payload.get(
        "predicted_cpu_utilization", payload.get("predicted_cpu_usage")
    )
    predicted_cpu: Optional[float] = None
    if raw_predicted_cpu is not None:
        predicted_cpu = _validate_percentage(
            raw_predicted_cpu, "predicted_cpu_utilization"
        )

    # Validate optional predicted Memory utilization
    raw_predicted_mem = payload.get(
        "predicted_memory_utilization",
        payload.get("predicted_memory_usage", payload.get("predicted_ram_usage")),
    )
    predicted_memory: Optional[float] = None
    if raw_predicted_mem is not None:
        predicted_memory = _validate_percentage(
            raw_predicted_mem, "predicted_memory_utilization"
        )

    # Validate optional ML workload classification
    workload_class = payload.get("workload_classification")
    if workload_class is not None:
        if not isinstance(workload_class, str) or not workload_class.strip():
            raise RecommendationValidationError(
                "Invalid 'workload_classification': expected non-empty string."
            )
        workload_class = workload_class.strip()

    # Validate optional ML anomaly detection results
    raw_anomaly = payload.get("anomaly_detection", payload.get("ml_anomaly"))
    anomaly_info: Optional[Dict[str, Any]] = None
    if raw_anomaly is not None:
        if isinstance(raw_anomaly, bool):
            anomaly_info = {
                "is_anomaly": raw_anomaly,
                "metric": payload.get("anomaly_metric", "unspecified_metric"),
                "score": payload.get("anomaly_score"),
                "details": payload.get("anomaly_details", "ML anomaly flag reported."),
            }
        elif isinstance(raw_anomaly, Mapping):
            is_anom = raw_anomaly.get(
                "is_anomaly", raw_anomaly.get("anomaly_detected", False)
            )
            if not isinstance(is_anom, bool):
                raise RecommendationValidationError(
                    "Invalid 'anomaly_detection.is_anomaly': expected bool."
                )
            metric_name = raw_anomaly.get("metric", "composite_telemetry")
            if not isinstance(metric_name, str) or not metric_name.strip():
                raise RecommendationValidationError(
                    "Invalid 'anomaly_detection.metric': expected non-empty string."
                )
            score = raw_anomaly.get("score", raw_anomaly.get("anomaly_score"))
            if score is not None:
                score = _validate_finite_float(score, "anomaly_detection.score")
            anomaly_info = {
                "is_anomaly": is_anom,
                "metric": metric_name.strip(),
                "score": score,
                "details": raw_anomaly.get(
                    "details",
                    raw_anomaly.get(
                        "evidence", "Anomalous pattern detected by ML model."
                    ),
                ),
            }
        else:
            raise RecommendationValidationError(
                "Invalid 'anomaly_detection': expected dict or bool."
            )

    # Optional scenario hardware power parameters for defensible rightsizing estimates
    scenario_params: Dict[str, Any] = {}
    for opt_num_key in (
        "idle_power_watts",
        "max_power_watts",
        "target_idle_power_watts",
        "target_max_power_watts",
        "duration_hours",
        "carbon_intensity",
        "pue",
    ):
        if payload.get(opt_num_key) is not None:
            scenario_params[opt_num_key] = _validate_finite_float(
                payload[opt_num_key], opt_num_key
            )
    for opt_str_key in ("region", "energy_scope"):
        if payload.get(opt_str_key) is not None:
            if (
                not isinstance(payload[opt_str_key], str)
                or not payload[opt_str_key].strip()
            ):
                raise RecommendationValidationError(
                    f"Invalid '{opt_str_key}': must be a non-empty string."
                )
            scenario_params[opt_str_key] = payload[opt_str_key].strip()

    return {
        "server_id": server_id,
        "cpu_usage": cpu_usage,
        "memory_usage": memory_usage,
        "disk_usage": disk_usage,
        "network_upload_mbps": network_upload_mbps,
        "network_download_mbps": network_download_mbps,
        "historical_metrics": validated_history,
        "predicted_cpu_utilization": predicted_cpu,
        "predicted_memory_utilization": predicted_memory,
        "workload_classification": workload_class,
        "anomaly_detection": anomaly_info,
        "data_source": data_source.strip(),
        "scenario_params": scenario_params,
    }


def _build_recommendation(
    *,
    server_id: str,
    recommendation_type: str,
    category: str,
    title: str,
    description: str,
    reason: str,
    priority: str,
    risk_level: str,
    confidence: str,
    evidence: Dict[str, Any],
    suggested_action: str,
    expected_impact: str,
    data_source: str,
    estimated_energy_saving_kwh: Optional[float] = None,
    estimated_carbon_saving_kg: Optional[float] = None,
    created_at: Optional[str] = None,
) -> RecommendationOutput:
    """Create a validated `RecommendationOutput` with a unique UUID4 and pending status."""
    timestamp = (
        created_at
        if created_at is not None
        else datetime.now(timezone.utc).isoformat()
    )
    return RecommendationOutput(
        recommendation_id=str(uuid.uuid4()),
        server_id=server_id,
        recommendation_type=recommendation_type,
        category=category,
        title=title,
        description=description,
        reason=reason,
        priority=priority,
        severity=priority,
        risk_level=risk_level,
        confidence=confidence,
        evidence=evidence,
        suggested_action=suggested_action,
        expected_impact=expected_impact,
        estimated_energy_saving_kwh=estimated_energy_saving_kwh,
        estimated_carbon_saving_kg=estimated_carbon_saving_kg,
        approval_status=APPROVAL_PENDING,
        created_at=timestamp,
        data_source=data_source,
    )


class RecommendationEngine:
    """Rule-based, explainable Optimization Recommendation Engine for GreenOps."""

    def __init__(
        self,
        thresholds: Optional[RecommendationThresholds] = None,
    ) -> None:
        """Initialize the recommendation engine with configurable thresholds."""
        self.thresholds = thresholds or RecommendationThresholds()

    def evaluate_server(
        self,
        metrics_payload: Mapping[str, Any],
        *,
        seen_conditions: Optional[Set[Tuple[str, str]]] = None,
    ) -> List[Dict[str, Any]]:
        """Evaluate a single server's metrics against all recommendation rules."""
        validated = validate_server_metrics(metrics_payload)
        server_id: str = validated["server_id"]
        cpu_usage: float = validated["cpu_usage"]
        memory_usage: float = validated["memory_usage"]
        disk_usage: float = validated["disk_usage"]
        net_up: float = validated["network_upload_mbps"]
        net_down: float = validated["network_download_mbps"]
        history: Optional[List[Dict[str, Any]]] = validated["historical_metrics"]
        predicted_cpu: Optional[float] = validated["predicted_cpu_utilization"]
        predicted_mem: Optional[float] = validated["predicted_memory_utilization"]
        workload_class: Optional[str] = validated["workload_classification"]
        anomaly: Optional[Dict[str, Any]] = validated["anomaly_detection"]
        data_source: str = validated["data_source"]
        scenario_params: Dict[str, Any] = validated["scenario_params"]

        if seen_conditions is None:
            seen_conditions = set()

        recommendations: List[Dict[str, Any]] = []

        def _add_if_unique(rec: RecommendationOutput) -> None:
            condition_key = (rec.server_id, rec.recommendation_type)
            if condition_key not in seen_conditions:
                seen_conditions.add(condition_key)
                recommendations.append(rec.to_dict())

        hist_cpu = (
            [h["cpu_usage"] for h in history if "cpu_usage" in h] if history else None
        )
        hist_mem = (
            [h["memory_usage"] for h in history if "memory_usage" in h]
            if history
            else None
        )

        # ------------------------------------------------------------------
        # RULE A: UNDERUTILIZED SERVER (CPU consistently < 10%, Priority: Medium)
        # ------------------------------------------------------------------
        is_underutilized, avg_cpu = check_underutilized_cpu(
            cpu_usage=cpu_usage,
            threshold_percent=self.thresholds.underutilized_cpu_threshold,
            historical_cpu_samples=hist_cpu,
        )
        if is_underutilized:
            energy_sav, carbon_sav, scenario_meta = estimate_rightsizing_scenario_savings(
                server_id=server_id,
                cpu_usage=avg_cpu,
                baseline_idle_watts=scenario_params.get("idle_power_watts"),
                baseline_max_watts=scenario_params.get("max_power_watts"),
                target_idle_watts=scenario_params.get("target_idle_power_watts"),
                target_max_watts=scenario_params.get("target_max_power_watts"),
                duration_hours=scenario_params.get("duration_hours", 1.0),
                carbon_intensity=scenario_params.get("carbon_intensity"),
                region=scenario_params.get("region", "example_region"),
                energy_scope=scenario_params.get("energy_scope", "it_only"),
                pue=scenario_params.get("pue", 1.0),
                data_source=data_source,
            )
            evidence_a: Dict[str, Any] = {
                "metric": "cpu_usage",
                "current_cpu_usage_percent": cpu_usage,
                "observed_average_cpu_percent": avg_cpu,
                "current_memory_usage_percent": memory_usage,
                "threshold_percent": self.thresholds.underutilized_cpu_threshold,
                "historical_samples_evaluated": len(hist_cpu) if hist_cpu else 0,
                "measurement_type": "observed_telemetry",
            }
            if workload_class:
                evidence_a["workload_classification"] = workload_class
            if scenario_meta is not None:
                evidence_a["scenario_savings_estimate"] = scenario_meta

            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_UNDERUTILIZED_SERVER,
                    category="infrastructure_optimization",
                    title="Underutilized Server — Review Rightsizing",
                    description=(
                        f"Server '{server_id}' has CPU utilization consistently below "
                        f"{self.thresholds.underutilized_cpu_threshold}% "
                        f"(observed: {avg_cpu}%). Review server rightsizing to a smaller "
                        "instance or capacity tier after human verification."
                    ),
                    reason=(
                        f"CPU utilization ({avg_cpu}%) is below the "
                        f"{self.thresholds.underutilized_cpu_threshold}% underutilization threshold."
                    ),
                    priority=PRIORITY_MEDIUM,
                    risk_level="Low",
                    confidence="High" if hist_cpu else "Medium",
                    evidence=evidence_a,
                    suggested_action=(
                        "Review server rightsizing options and approve migration to a "
                        "lower-capacity hardware profile or instance size if peak "
                        "workload requirements permit."
                    ),
                    expected_impact=(
                        "Reduces idle baseline power consumption and over-provisioned compute capacity."
                    ),
                    estimated_energy_saving_kwh=energy_sav,
                    estimated_carbon_saving_kg=carbon_sav,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE B: HIGH CPU UTILIZATION (CPU consistently > 90%, Priority: High)
        # ------------------------------------------------------------------
        all_cpu_samples = [cpu_usage, *(hist_cpu or [])]
        is_high_cpu = all(
            val > self.thresholds.high_cpu_threshold for val in all_cpu_samples
        )
        if is_high_cpu:
            avg_high_cpu = round(sum(all_cpu_samples) / len(all_cpu_samples), 4)
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_HIGH_CPU_UTILIZATION,
                    category="resource_utilization",
                    title="High CPU Utilization — Capacity Investigation",
                    description=(
                        f"Server '{server_id}' exhibits CPU utilization consistently "
                        f"above {self.thresholds.high_cpu_threshold}% "
                        f"(current: {cpu_usage}%, average: {avg_high_cpu}%). "
                        "Investigate compute capacity and workload saturation."
                    ),
                    reason=(
                        f"CPU utilization ({avg_high_cpu}%) exceeds the "
                        f"{self.thresholds.high_cpu_threshold}% saturation threshold."
                    ),
                    priority=PRIORITY_HIGH,
                    risk_level="Medium",
                    confidence="High",
                    evidence={
                        "metric": "cpu_usage",
                        "current_cpu_usage_percent": cpu_usage,
                        "observed_average_cpu_percent": avg_high_cpu,
                        "threshold_percent": self.thresholds.high_cpu_threshold,
                        "historical_samples_evaluated": len(hist_cpu) if hist_cpu else 0,
                        "measurement_type": "observed_telemetry",
                    },
                    suggested_action=(
                        "Investigate CPU-intensive processes, profile application bottlenecks, "
                        "or evaluate scaling/load-balancing capacity with operator approval."
                    ),
                    expected_impact=(
                        "Prevents CPU throttling, request latency spikes, and service degradation."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE C: HIGH MEMORY UTILIZATION (Memory consistently > 85%, Priority: High)
        # ------------------------------------------------------------------
        all_mem_samples = [memory_usage, *(hist_mem or [])]
        is_high_mem = all(
            val > self.thresholds.high_memory_threshold for val in all_mem_samples
        )
        if is_high_mem:
            avg_high_mem = round(sum(all_mem_samples) / len(all_mem_samples), 4)
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_HIGH_MEMORY_UTILIZATION,
                    category="resource_utilization",
                    title="High Memory Utilization — Memory Optimization",
                    description=(
                        f"Server '{server_id}' has memory utilization consistently "
                        f"above {self.thresholds.high_memory_threshold}% "
                        f"(current: {memory_usage}%, average: {avg_high_mem}%). "
                        "Recommend memory optimization to prevent OOM or swap thrashing."
                    ),
                    reason=(
                        f"Memory utilization ({avg_high_mem}%) exceeds the "
                        f"{self.thresholds.high_memory_threshold}% threshold."
                    ),
                    priority=PRIORITY_HIGH,
                    risk_level="Medium",
                    confidence="High",
                    evidence={
                        "metric": "memory_usage",
                        "current_memory_usage_percent": memory_usage,
                        "observed_average_memory_percent": avg_high_mem,
                        "threshold_percent": self.thresholds.high_memory_threshold,
                        "historical_samples_evaluated": len(hist_mem) if hist_mem else 0,
                        "measurement_type": "observed_telemetry",
                    },
                    suggested_action=(
                        "Inspect application memory footprint for leaks or oversized caches, "
                        "optimize memory allocation, or review memory capacity requirements."
                    ),
                    expected_impact=(
                        "Mitigates out-of-memory (OOM) terminations and excessive disk swap I/O."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE D: HIGH DISK UTILIZATION (Disk > 85%, Priority: Medium)
        # ------------------------------------------------------------------
        if disk_usage > self.thresholds.high_disk_threshold:
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_HIGH_DISK_UTILIZATION,
                    category="resource_utilization",
                    title="High Disk Utilization — Storage Optimization",
                    description=(
                        f"Server '{server_id}' disk utilization is {disk_usage}%, "
                        f"exceeding the {self.thresholds.high_disk_threshold}% threshold. "
                        "Recommend storage optimization and lifecycle cleanup."
                    ),
                    reason=(
                        f"Disk utilization ({disk_usage}%) exceeds the "
                        f"{self.thresholds.high_disk_threshold}% storage capacity threshold."
                    ),
                    priority=PRIORITY_MEDIUM,
                    risk_level="Low",
                    confidence="High",
                    evidence={
                        "metric": "disk_usage",
                        "current_disk_usage_percent": disk_usage,
                        "threshold_percent": self.thresholds.high_disk_threshold,
                        "measurement_type": "observed_telemetry",
                    },
                    suggested_action=(
                        "Audit unattached volumes, rotate or compress stale logs/artifacts, "
                        "and implement storage lifecycle policies after operator review."
                    ),
                    expected_impact=(
                        "Reclaims storage capacity and prevents disk-full write failures."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE E: LOW NETWORK ACTIVITY (Sustained across history only, Priority: Low)
        # ------------------------------------------------------------------
        is_low_net, net_evidence = evaluate_sustained_low_network_activity(
            current_upload_mbps=net_up,
            current_download_mbps=net_down,
            historical_metrics=history,
            threshold_mbps=self.thresholds.low_network_mbps_threshold,
            min_historical_samples=self.thresholds.min_historical_network_samples,
        )
        if is_low_net and net_evidence is not None:
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_LOW_NETWORK_ACTIVITY,
                    category="infrastructure_optimization",
                    title="Sustained Low Network Activity — Review Scheduling or Consolidation",
                    description=(
                        f"Server '{server_id}' shows sustained low network activity "
                        f"(average combined throughput: {net_evidence['average_combined_mbps']} Mbps "
                        f"across current and {net_evidence['historical_sample_count']} historical samples). "
                        "Note: Low network activity alone does not prove a server is unnecessary."
                    ),
                    reason=(
                        f"Combined network throughput remained below "
                        f"{self.thresholds.low_network_mbps_threshold} Mbps across historical observations."
                    ),
                    priority=PRIORITY_LOW,
                    risk_level="Low",
                    confidence="Medium",
                    evidence=net_evidence,
                    suggested_action=(
                        "Investigate whether the server runs periodic batch jobs, internal worker "
                        "tasks, or standby services, and evaluate workload scheduling or consolidation "
                        "if appropriate."
                    ),
                    expected_impact=(
                        "Identifies candidates for off-peak batch scheduling or consolidation."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE F: ANOMALY DETECTED (ML anomaly reported, Priority: High)
        # ------------------------------------------------------------------
        if anomaly is not None and anomaly.get("is_anomaly") is True:
            anomaly_metric = anomaly.get("metric", "composite_telemetry")
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_ANOMALY_DETECTED,
                    category="predictive",
                    title=f"Telemetry Anomaly Detected ({anomaly_metric}) — Investigation Required",
                    description=(
                        f"ML anomaly detection reported an anomalous pattern on server "
                        f"'{server_id}' for metric '{anomaly_metric}'. "
                        f"Details: {anomaly.get('details')}"
                    ),
                    reason=f"ML anomaly detector flagged '{anomaly_metric}'.",
                    priority=PRIORITY_HIGH,
                    risk_level="Medium",
                    confidence="Medium",
                    evidence={
                        "metric": anomaly_metric,
                        "anomaly_detected": True,
                        "anomaly_score": anomaly.get("score"),
                        "anomaly_details": anomaly.get("details"),
                        "current_cpu_usage_percent": cpu_usage,
                        "current_memory_usage_percent": memory_usage,
                        "current_disk_usage_percent": disk_usage,
                        "measurement_type": "ml_anomaly_detection",
                    },
                    suggested_action=(
                        f"Investigate recent workload changes, deployments, or runaway processes "
                        f"affecting '{anomaly_metric}' on server '{server_id}'."
                    ),
                    expected_impact=(
                        "Detects abnormal resource consumption or runaway workloads early."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source=data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE G: PREDICTED CAPACITY PRESSURE (Predicted CPU > 90%, Priority: High)
        # ------------------------------------------------------------------
        if (
            predicted_cpu is not None
            and predicted_cpu > self.thresholds.predicted_cpu_threshold
        ):
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_PREDICTED_CAPACITY_PRESSURE,
                    category="predictive",
                    title="Predicted CPU Capacity Pressure — Proactive Capacity Planning",
                    description=(
                        f"ML forecasting predicts CPU utilization of {predicted_cpu}% on "
                        f"server '{server_id}' (exceeding the {self.thresholds.predicted_cpu_threshold}% "
                        f"planning threshold; current measured CPU is {cpu_usage}%). "
                        "This is a model forecast, not a current physical measurement."
                    ),
                    reason=(
                        f"ML forecast predicts CPU utilization ({predicted_cpu}%) will exceed "
                        f"{self.thresholds.predicted_cpu_threshold}%."
                    ),
                    priority=PRIORITY_HIGH,
                    risk_level="Medium",
                    confidence="Medium",
                    evidence={
                        "metric": "predicted_cpu_utilization",
                        "predicted_cpu_utilization_percent": predicted_cpu,
                        "current_measured_cpu_usage_percent": cpu_usage,
                        "threshold_percent": self.thresholds.predicted_cpu_threshold,
                        "is_prediction": True,
                        "measurement_type": "ml_forecast_not_current_measurement",
                    },
                    suggested_action=(
                        "Review upcoming workload schedules and prepare capacity scaling "
                        "or load distribution plans subject to operator approval."
                    ),
                    expected_impact=(
                        "Prevents forecasted compute bottlenecks before saturation occurs."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source="ml_prediction" if data_source == "measured" else data_source,
                )
            )

        # ------------------------------------------------------------------
        # RULE H: PREDICTED MEMORY PRESSURE (Predicted Memory > 85%, Priority: High)
        # ------------------------------------------------------------------
        if (
            predicted_mem is not None
            and predicted_mem > self.thresholds.predicted_memory_threshold
        ):
            _add_if_unique(
                _build_recommendation(
                    server_id=server_id,
                    recommendation_type=REC_PREDICTED_MEMORY_PRESSURE,
                    category="predictive",
                    title="Predicted Memory Capacity Pressure — Proactive Memory Planning",
                    description=(
                        f"ML forecasting predicts memory utilization of {predicted_mem}% on "
                        f"server '{server_id}' (exceeding the {self.thresholds.predicted_memory_threshold}% "
                        f"planning threshold; current measured memory is {memory_usage}%). "
                        "This is a model forecast, not a current physical measurement."
                    ),
                    reason=(
                        f"ML forecast predicts memory utilization ({predicted_mem}%) will exceed "
                        f"{self.thresholds.predicted_memory_threshold}%."
                    ),
                    priority=PRIORITY_HIGH,
                    risk_level="Medium",
                    confidence="Medium",
                    evidence={
                        "metric": "predicted_memory_utilization",
                        "predicted_memory_utilization_percent": predicted_mem,
                        "current_measured_memory_usage_percent": memory_usage,
                        "threshold_percent": self.thresholds.predicted_memory_threshold,
                        "is_prediction": True,
                        "measurement_type": "ml_forecast_not_current_measurement",
                    },
                    suggested_action=(
                        "Review forecasted memory growth and evaluate memory allocation "
                        "or workload rebalancing prior to saturation."
                    ),
                    expected_impact=(
                        "Prevents forecasted memory exhaustion and swap degradation."
                    ),
                    estimated_energy_saving_kwh=None,
                    estimated_carbon_saving_kg=None,
                    data_source="ml_prediction" if data_source == "measured" else data_source,
                )
            )

        return recommendations

    def evaluate(
        self,
        servers: Union[Mapping[str, Any], Iterable[Mapping[str, Any]]],
    ) -> List[Dict[str, Any]]:
        """Evaluate either a single server dict or a collection of server dicts."""
        if isinstance(servers, Mapping):
            return self.evaluate_server(servers)

        if not isinstance(servers, Iterable) or isinstance(servers, (str, bytes)):
            raise RecommendationValidationError(
                "Input must be a server metrics dict or an iterable of server metric dicts."
            )

        seen_conditions: Set[Tuple[str, str]] = set()
        all_recommendations: List[Dict[str, Any]] = []
        for server_payload in servers:
            server_recs = self.evaluate_server(
                server_payload,
                seen_conditions=seen_conditions,
            )
            all_recommendations.extend(server_recs)

        return all_recommendations


def generate_recommendations(
    servers: Union[Mapping[str, Any], Iterable[Mapping[str, Any]]],
    *,
    thresholds: Optional[RecommendationThresholds] = None,
) -> List[Dict[str, Any]]:
    """Convenience function to evaluate one or more servers and return recommendations."""
    engine = RecommendationEngine(thresholds=thresholds)
    return engine.evaluate(servers)


if __name__ == "__main__":
    sample_servers = [
        {
            "server_id": "server_underutilized_01",
            "cpu_usage": 6.5,
            "memory_usage": 32.0,
            "disk_usage": 45.0,
            "network_upload_mbps": 12.0,
            "network_download_mbps": 25.0,
            "idle_power_watts": 80.0,
            "max_power_watts": 200.0,
            "target_idle_power_watts": 40.0,
            "target_max_power_watts": 100.0,
            "duration_hours": 24.0,
            "carbon_intensity": 0.7,
            "region": "example_region",
            "energy_scope": "it_only",
            "pue": 1.2,
            "data_source": "simulated",
        },
        {
            "server_id": "server_overloaded_02",
            "cpu_usage": 94.2,
            "memory_usage": 89.5,
            "disk_usage": 88.0,
            "network_upload_mbps": 150.0,
            "network_download_mbps": 320.0,
            "anomaly_detection": {
                "is_anomaly": True,
                "metric": "cpu_usage",
                "score": 0.96,
                "details": "Sudden 3.4x spike above 7-day baseline.",
            },
            "predicted_cpu_utilization": 95.8,
            "data_source": "measured",
        },
    ]
    output = generate_recommendations(sample_servers)
    print(json.dumps(output, indent=2))
