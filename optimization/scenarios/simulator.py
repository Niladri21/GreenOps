"""What-if Scenario Simulator for GreenOps infrastructure optimizations (`optimization.scenarios.simulator`).

Allows users and operators to evaluate hypothetical infrastructure optimization
scenarios before applying any changes:
    1. Workload consolidation (`workload_consolidation`)
    2. Server rightsizing (`server_rightsizing`)
    3. Reduction of over-provisioned resources (`overprovisioned_reduction`)
    4. CPU utilization optimization (`cpu_utilization_optimization`)
    5. Memory utilization optimization (`memory_utilization_optimization`)
    6. Infrastructure capacity planning (`capacity_planning`)

Safety & Scientific Rules:
    - Reuses `optimization.energy.estimator` and `optimization.carbon.calculator`.
    - Never assumes a server can be decommissioned solely due to low CPU utilization;
      evaluates CPU, RAM, disk, network, and minimum high-availability server constraints.
    - Prevents or flags proposed configurations that exceed configurable safe capacity
      thresholds (`max_safe_cpu_percent`, `max_safe_ram_percent`, `max_safe_disk_percent`).
    - Explicitly marks all outputs with `is_simulated=True` and `data_category='simulated_projection'`.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.energy.hardware_profiles import (
    DEFAULT_HARDWARE_PROFILES,
    HardwarePowerProfile,
    get_hardware_profile,
)

try:
    from .baseline import build_baseline_state
    from .comparison import compare_baseline_and_proposed
except ImportError:
    from baseline import build_baseline_state  # type: ignore[no-redef]
    from comparison import compare_baseline_and_proposed  # type: ignore[no-redef]


# Supported Scenario Types
SCENARIO_WORKLOAD_CONSOLIDATION: str = "workload_consolidation"
SCENARIO_SERVER_RIGHTSIZING: str = "server_rightsizing"
SCENARIO_OVERPROVISIONED_REDUCTION: str = "overprovisioned_reduction"
SCENARIO_CPU_OPTIMIZATION: str = "cpu_utilization_optimization"
SCENARIO_MEMORY_OPTIMIZATION: str = "memory_utilization_optimization"
SCENARIO_CAPACITY_PLANNING: str = "capacity_planning"

SUPPORTED_SCENARIO_TYPES: Tuple[str, ...] = (
    SCENARIO_WORKLOAD_CONSOLIDATION,
    SCENARIO_SERVER_RIGHTSIZING,
    SCENARIO_OVERPROVISIONED_REDUCTION,
    SCENARIO_CPU_OPTIMIZATION,
    SCENARIO_MEMORY_OPTIMIZATION,
    SCENARIO_CAPACITY_PLANNING,
)


class ScenarioSimulationError(ValueError):
    """Raised when scenario simulation inputs or parameters are invalid."""


@dataclass(frozen=True)
class CapacitySafetyConfig:
    """Configurable safety thresholds and headroom margins for scenario simulation.

    Attributes:
        max_safe_cpu_percent: Maximum safe CPU utilization after optimization (default 75%).
        max_safe_ram_percent: Maximum safe RAM utilization after optimization (default 80%).
        max_safe_disk_percent: Maximum safe Disk utilization after optimization (default 80%).
        safety_headroom_percent: Minimum required resource headroom buffer (default 20%).
        min_active_servers_for_ha: Minimum active servers to preserve availability/redundancy (default 2
            when baseline has >= 2 servers, else 1).
    """

    max_safe_cpu_percent: float = 75.0
    max_safe_ram_percent: float = 80.0
    max_safe_disk_percent: float = 80.0
    safety_headroom_percent: float = 20.0
    min_active_servers_for_ha: int = 2

    def __post_init__(self) -> None:
        for attr in (
            "max_safe_cpu_percent",
            "max_safe_ram_percent",
            "max_safe_disk_percent",
            "safety_headroom_percent",
        ):
            val = getattr(self, attr)
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ScenarioSimulationError(f"{attr} must be numeric.")
            fval = float(val)
            if math.isnan(fval) or math.isinf(fval) or fval <= 0.0 or fval >= 100.0:
                raise ScenarioSimulationError(
                    f"{attr} must be strictly between 0 and 100, got {val}."
                )
        if isinstance(self.min_active_servers_for_ha, bool) or not isinstance(
            self.min_active_servers_for_ha, int
        ) or self.min_active_servers_for_ha < 1:
            raise ScenarioSimulationError(
                "min_active_servers_for_ha must be an integer >= 1."
            )


class ScenarioSimulationResult(BaseModel):
    """Structured JSON-serializable result of a scenario simulation."""

    model_config = ConfigDict(extra="forbid")

    scenario_type: str = Field(..., description="Type of scenario simulated.")
    scenario_name: str = Field(..., description="Human-readable scenario title.")
    baseline: Dict[str, Any] = Field(
        ..., description="Baseline infrastructure utilization, energy, and carbon state."
    )
    proposed: Dict[str, Any] = Field(
        ..., description="Proposed infrastructure utilization, energy, and carbon state."
    )
    projected_savings: Dict[str, Any] = Field(
        ..., description="Projected energy, carbon, server count, and electricity cost deltas."
    )
    capacity_analysis: Dict[str, Any] = Field(
        ..., description="Remaining headroom, post-optimization utilization, and capacity risk."
    )
    is_safe_to_apply: bool = Field(
        ...,
        description="True only if proposed utilization respects all CPU, RAM, disk, and HA limits.",
    )
    capacity_risk_level: str = Field(
        ..., description="Risk classification ('Low', 'Medium', 'High', 'Critical')."
    )
    risks_and_warnings: List[str] = Field(
        ..., description="Explicit operational, capacity, or availability warnings."
    )
    assumptions: List[str] = Field(
        ..., description="Modeling assumptions and constraints applied."
    )
    data_category: str = Field(
        default="simulated_projection",
        description="Always 'simulated_projection' to distinguish from measured telemetry.",
    )
    is_simulated: bool = Field(
        default=True,
        description="Always True; projected savings are never claimed as guaranteed actuals.",
    )
    simulated_at: str = Field(..., description="ISO-8601 UTC timestamp.")

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return self.model_dump()


def _validate_finite_num(value: Any, field_name: str) -> float:
    if value is None:
        raise ScenarioSimulationError(f"Missing required parameter: '{field_name}'.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScenarioSimulationError(
            f"Invalid type for '{field_name}': expected int or float, got {type(value).__name__}."
        )
    fval = float(value)
    if math.isnan(fval) or math.isinf(fval):
        raise ScenarioSimulationError(
            f"Invalid value for '{field_name}': must be a finite number."
        )
    return fval


def _validate_pct(value: Any, field_name: str) -> float:
    fval = _validate_finite_num(value, field_name)
    if fval < 0.0 or fval > 100.0:
        raise ScenarioSimulationError(
            f"Invalid '{field_name}' ({fval}): percentage must be between 0 and 100."
        )
    return fval


def _normalize_servers_input(
    payload: Mapping[str, Any],
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Normalize either an explicit `servers` list or aggregate fleet parameters into server dicts."""
    assumptions: List[str] = []
    raw_servers = payload.get("servers")

    default_profile_name = payload.get(
        "hardware_profile", payload.get("server_type", "standard_rack")
    )
    default_idle = payload.get("idle_power_watts")
    default_max = payload.get(
        "max_power_watts", payload.get("peak_power_watts")
    )

    if default_idle is None or default_max is None:
        if not isinstance(default_profile_name, str) or not default_profile_name.strip():
            raise ScenarioSimulationError(
                "Invalid 'hardware_profile': must be a non-empty string."
            )
        try:
            prof = get_hardware_profile(
                default_profile_name.strip(), custom_profiles=custom_profiles
            )
        except (KeyError, ValueError) as exc:
            raise ScenarioSimulationError(str(exc)) from exc
        if default_idle is None:
            default_idle = prof.idle_power_watts
            assumptions.append(
                f"Used hardware profile '{prof.profile_name}' idle power ({default_idle} W)."
            )
        if default_max is None:
            default_max = prof.max_power_watts
            assumptions.append(
                f"Used hardware profile '{prof.profile_name}' max power ({default_max} W)."
            )

    default_idle_val = _validate_finite_num(default_idle, "idle_power_watts")
    default_max_val = _validate_finite_num(default_max, "max_power_watts")
    if default_idle_val < 0.0 or default_max_val < default_idle_val:
        raise ScenarioSimulationError(
            f"Invalid hardware power range: idle={default_idle_val} W, max={default_max_val} W."
        )

    if raw_servers is not None:
        if not isinstance(raw_servers, list) or len(raw_servers) == 0:
            raise ScenarioSimulationError(
                "Invalid 'servers': must be a non-empty list of server dictionaries."
            )
        normalized: List[Dict[str, Any]] = []
        for idx, srv in enumerate(raw_servers):
            if not isinstance(srv, Mapping):
                raise ScenarioSimulationError(
                    f"Invalid servers[{idx}]: expected dict."
                )
            sid = srv.get("server_id", f"server_{idx + 1:03d}")
            if not isinstance(sid, str) or not sid.strip():
                raise ScenarioSimulationError(
                    f"Invalid servers[{idx}].server_id: must be non-empty string."
                )
            cpu = _validate_pct(srv.get("cpu_usage"), f"servers[{idx}].cpu_usage")
            ram_raw = (
                srv.get("ram_usage")
                if "ram_usage" in srv
                else srv.get("memory_usage", payload.get("ram_usage", payload.get("memory_usage")))
            )
            ram = _validate_pct(ram_raw, f"servers[{idx}].ram_usage")
            disk = _validate_pct(
                srv.get("disk_usage", payload.get("disk_usage", 40.0)),
                f"servers[{idx}].disk_usage",
            )
            net = _validate_finite_num(
                srv.get(
                    "network_mbps",
                    srv.get("network_upload_mbps", 0.0)
                    + srv.get("network_download_mbps", 0.0)
                    if ("network_upload_mbps" in srv or "network_download_mbps" in srv)
                    else payload.get("network_mbps", 10.0),
                ),
                f"servers[{idx}].network_mbps",
            )
            if net < 0.0:
                raise ScenarioSimulationError(
                    f"Invalid servers[{idx}].network_mbps: cannot be negative."
                )

            srv_profile_name = srv.get("hardware_profile", srv.get("server_type"))
            s_idle = srv.get("idle_power_watts")
            s_max = srv.get("max_power_watts", srv.get("peak_power_watts"))
            if (s_idle is None or s_max is None) and srv_profile_name is not None:
                try:
                    s_prof = get_hardware_profile(
                        str(srv_profile_name), custom_profiles=custom_profiles
                    )
                except (KeyError, ValueError) as exc:
                    raise ScenarioSimulationError(str(exc)) from exc
                s_idle = s_prof.idle_power_watts if s_idle is None else s_idle
                s_max = s_prof.max_power_watts if s_max is None else s_max

            idle_w = (
                _validate_finite_num(s_idle, f"servers[{idx}].idle_power_watts")
                if s_idle is not None
                else default_idle_val
            )
            max_w = (
                _validate_finite_num(s_max, f"servers[{idx}].max_power_watts")
                if s_max is not None
                else default_max_val
            )
            if idle_w < 0.0 or max_w < idle_w:
                raise ScenarioSimulationError(
                    f"Invalid power configuration on servers[{idx}]: idle={idle_w}, max={max_w}."
                )

            normalized.append(
                {
                    "server_id": sid.strip(),
                    "cpu_usage": cpu,
                    "ram_usage": ram,
                    "disk_usage": disk,
                    "network_mbps": net,
                    "idle_power_watts": idle_w,
                    "max_power_watts": max_w,
                }
            )
        return normalized, assumptions

    # Aggregate fleet input mode (e.g., active_servers=10, average_cpu_usage=15%, average_ram_usage=30%)
    raw_count = payload.get("active_servers", payload.get("num_servers"))
    if raw_count is None:
        raise ScenarioSimulationError(
            "Missing required input: provide either 'servers' list or 'active_servers' count."
        )
    if isinstance(raw_count, bool) or not isinstance(raw_count, int) or raw_count < 1:
        raise ScenarioSimulationError(
            f"Invalid 'active_servers' ({raw_count}): must be an integer >= 1."
        )

    avg_cpu_raw = payload.get(
        "cpu_usage", payload.get("average_cpu_usage", payload.get("cpu_utilization"))
    )
    avg_ram_raw = payload.get(
        "ram_usage",
        payload.get(
            "memory_usage",
            payload.get("average_ram_usage", payload.get("ram_utilization")),
        ),
    )
    avg_cpu = _validate_pct(avg_cpu_raw, "cpu_usage")
    avg_ram = _validate_pct(avg_ram_raw, "ram_usage")
    avg_disk = _validate_pct(payload.get("disk_usage", 40.0), "disk_usage")
    avg_net = _validate_finite_num(payload.get("network_mbps", 10.0), "network_mbps")
    if avg_net < 0.0:
        raise ScenarioSimulationError("Invalid 'network_mbps': cannot be negative.")

    synthesized = [
        {
            "server_id": f"server_{i + 1:03d}",
            "cpu_usage": avg_cpu,
            "ram_usage": avg_ram,
            "disk_usage": avg_disk,
            "network_mbps": avg_net,
            "idle_power_watts": default_idle_val,
            "max_power_watts": default_max_val,
        }
        for i in range(raw_count)
    ]
    assumptions.append(
        f"Constructed homogeneous baseline fleet of {raw_count} servers from aggregate utilization metrics."
    )
    return synthesized, assumptions


class ScenarioSimulator:
    """Evaluates hypothetical GreenOps infrastructure optimization scenarios."""

    def __init__(
        self,
        safety_config: Optional[CapacitySafetyConfig] = None,
        custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
    ) -> None:
        """Initialize the ScenarioSimulator with configurable safety limits and hardware profiles."""
        self.safety_config = safety_config or CapacitySafetyConfig()
        self._profiles: Dict[str, HardwarePowerProfile] = dict(DEFAULT_HARDWARE_PROFILES)
        if custom_profiles:
            self._profiles.update(custom_profiles)

    def simulate(self, payload: Mapping[str, Any]) -> Dict[str, Any]:
        """Run a what-if optimization scenario simulation and return a JSON-serializable result."""
        if not isinstance(payload, Mapping):
            raise ScenarioSimulationError(
                f"Scenario input must be a mapping/dict, got {type(payload).__name__}."
            )

        scenario_type = str(
            payload.get("scenario_type", SCENARIO_WORKLOAD_CONSOLIDATION)
        ).strip()
        if scenario_type not in SUPPORTED_SCENARIO_TYPES:
            raise ScenarioSimulationError(
                f"Unsupported 'scenario_type' ('{scenario_type}'). "
                f"Supported types: {SUPPORTED_SCENARIO_TYPES}."
            )

        duration_hours = _validate_finite_num(
            payload.get("duration_hours", 1.0), "duration_hours"
        )
        if duration_hours <= 0.0:
            raise ScenarioSimulationError(
                f"Invalid 'duration_hours' ({duration_hours}): must be > 0."
            )

        pue = _validate_finite_num(payload.get("pue", 1.2), "pue")
        if pue < 1.0:
            raise ScenarioSimulationError(f"Invalid 'pue' ({pue}): must be >= 1.0.")

        carbon_intensity = _validate_finite_num(
            payload.get("carbon_intensity", 0.7), "carbon_intensity"
        )
        if carbon_intensity < 0.0:
            raise ScenarioSimulationError(
                f"Invalid 'carbon_intensity' ({carbon_intensity}): cannot be negative."
            )

        region = str(payload.get("region", "example_region")).strip()
        if not region:
            raise ScenarioSimulationError("Invalid 'region': must be non-empty string.")

        energy_scope = str(payload.get("energy_scope", "it_only")).strip()
        if energy_scope not in ("it_only", "facility_included"):
            raise ScenarioSimulationError(
                "Invalid 'energy_scope': must be 'it_only' or 'facility_included'."
            )
        if energy_scope == "facility_included" and pue > 1.0 and "pue" in payload:
            raise ScenarioSimulationError(
                "Double PUE application prevented: 'energy_scope' is 'facility_included', "
                "so PUE > 1.0 cannot be applied again."
            )

        electricity_cost_per_kwh: Optional[float] = None
        if payload.get("electricity_cost_per_kwh") is not None:
            electricity_cost_per_kwh = _validate_finite_num(
                payload["electricity_cost_per_kwh"], "electricity_cost_per_kwh"
            )
            if electricity_cost_per_kwh < 0.0:
                raise ScenarioSimulationError(
                    "Invalid 'electricity_cost_per_kwh': cannot be negative."
                )

        # Allow per-call override of safety thresholds
        max_safe_cpu = _validate_pct(
            payload.get("max_safe_cpu_percent", self.safety_config.max_safe_cpu_percent),
            "max_safe_cpu_percent",
        )
        max_safe_ram = _validate_pct(
            payload.get("max_safe_ram_percent", self.safety_config.max_safe_ram_percent),
            "max_safe_ram_percent",
        )
        max_safe_disk = _validate_pct(
            payload.get("max_safe_disk_percent", self.safety_config.max_safe_disk_percent),
            "max_safe_disk_percent",
        )
        if max_safe_cpu <= 0.0 or max_safe_ram <= 0.0 or max_safe_disk <= 0.0:
            raise ScenarioSimulationError(
                "Safe capacity thresholds must be strictly greater than 0%."
            )

        servers, assumptions = _normalize_servers_input(
            payload, custom_profiles=self._profiles
        )
        baseline_count = len(servers)

        baseline_state = build_baseline_state(
            servers,
            duration_hours=duration_hours,
            pue=pue,
            carbon_intensity=carbon_intensity,
            region=region,
            energy_scope=energy_scope,
            electricity_cost_per_kwh=electricity_cost_per_kwh,
            custom_profiles=self._profiles,
        )

        proposed_changes = payload.get("proposed_changes", {})
        if not isinstance(proposed_changes, Mapping):
            raise ScenarioSimulationError("'proposed_changes' must be a dict/mapping.")

        proposed_servers, scenario_assumptions, warnings = self._build_proposed_fleet(
            scenario_type=scenario_type,
            baseline_servers=servers,
            proposed_changes=proposed_changes,
            max_safe_cpu=max_safe_cpu,
            max_safe_ram=max_safe_ram,
            max_safe_disk=max_safe_disk,
        )
        assumptions.extend(scenario_assumptions)

        proposed_state = build_baseline_state(
            proposed_servers,
            duration_hours=duration_hours,
            pue=pue,
            carbon_intensity=carbon_intensity,
            region=region,
            energy_scope=energy_scope,
            electricity_cost_per_kwh=electricity_cost_per_kwh,
            custom_profiles=self._profiles,
        )

        # Evaluate capacity and availability safety on the proposed fleet
        peak_prop_cpu = max(float(s["cpu_usage"]) for s in proposed_servers)
        peak_prop_ram = max(float(s["ram_usage"]) for s in proposed_servers)
        peak_prop_disk = max(float(s["disk_usage"]) for s in proposed_servers)
        prop_count = len(proposed_servers)

        cpu_headroom = round(100.0 - peak_prop_cpu, 4)
        ram_headroom = round(100.0 - peak_prop_ram, 4)
        disk_headroom = round(100.0 - peak_prop_disk, 4)

        exceeds_cpu = peak_prop_cpu > max_safe_cpu
        exceeds_ram = peak_prop_ram > max_safe_ram
        exceeds_disk = peak_prop_disk > max_safe_disk
        ha_violated = baseline_count >= 2 and prop_count < min(
            baseline_count, self.safety_config.min_active_servers_for_ha
        )

        if exceeds_cpu:
            warnings.append(
                f"CAPACITY VIOLATION: Proposed peak CPU utilization ({peak_prop_cpu:.2f}%) "
                f"exceeds safe threshold ({max_safe_cpu:.2f}%)."
            )
        if exceeds_ram:
            warnings.append(
                f"CAPACITY VIOLATION: Proposed peak RAM utilization ({peak_prop_ram:.2f}%) "
                f"exceeds safe threshold ({max_safe_ram:.2f}%)."
            )
        if exceeds_disk:
            warnings.append(
                f"CAPACITY VIOLATION: Proposed peak Disk utilization ({peak_prop_disk:.2f}%) "
                f"exceeds safe threshold ({max_safe_disk:.2f}%)."
            )
        if ha_violated:
            warnings.append(
                f"AVAILABILITY RISK: Consolidating from {baseline_count} servers down to "
                f"{prop_count} server removes high-availability redundancy (single point of failure)."
            )

        is_safe = not (exceeds_cpu or exceeds_ram or exceeds_disk or ha_violated)

        if peak_prop_cpu >= 95.0 or peak_prop_ram >= 95.0 or peak_prop_disk >= 95.0:
            risk_level = "Critical"
        elif not is_safe:
            risk_level = "High"
        elif (
            peak_prop_cpu > (max_safe_cpu - 10.0)
            or peak_prop_ram > (max_safe_ram - 10.0)
            or prop_count < baseline_count
        ):
            risk_level = "Medium"
        else:
            risk_level = "Low"

        savings = compare_baseline_and_proposed(
            baseline_state,
            proposed_state,
            electricity_cost_per_kwh=electricity_cost_per_kwh,
        )

        capacity_analysis = {
            "proposed_active_servers": prop_count,
            "servers_consolidated_or_decommissioned": max(0, baseline_count - prop_count),
            "peak_proposed_cpu_percent": round(peak_prop_cpu, 4),
            "peak_proposed_ram_percent": round(peak_prop_ram, 4),
            "peak_proposed_disk_percent": round(peak_prop_disk, 4),
            "remaining_cpu_headroom_percent": cpu_headroom,
            "remaining_ram_headroom_percent": ram_headroom,
            "remaining_disk_headroom_percent": disk_headroom,
            "max_safe_cpu_threshold_percent": max_safe_cpu,
            "max_safe_ram_threshold_percent": max_safe_ram,
            "max_safe_disk_threshold_percent": max_safe_disk,
            "within_safe_capacity_limits": is_safe,
            "capacity_risk_level": risk_level,
        }

        assumptions.extend(
            [
                "Never assumes a server can be decommissioned based on CPU alone; CPU, RAM, and Disk constraints are jointly enforced.",
                "All scenario outputs are simulated estimates (is_simulated=True) and must not be claimed as guaranteed physical savings.",
            ]
        )

        result = ScenarioSimulationResult(
            scenario_type=scenario_type,
            scenario_name=str(
                payload.get(
                    "scenario_name",
                    f"GreenOps {scenario_type.replace('_', ' ').title()} Simulation",
                )
            ),
            baseline=baseline_state,
            proposed=proposed_state,
            projected_savings=savings,
            capacity_analysis=capacity_analysis,
            is_safe_to_apply=is_safe,
            capacity_risk_level=risk_level,
            risks_and_warnings=warnings,
            assumptions=assumptions,
            data_category="simulated_projection",
            is_simulated=True,
            simulated_at=datetime.now(timezone.utc).isoformat(),
        )
        return result.to_dict()

    def _build_proposed_fleet(
        self,
        *,
        scenario_type: str,
        baseline_servers: List[Dict[str, Any]],
        proposed_changes: Mapping[str, Any],
        max_safe_cpu: float,
        max_safe_ram: float,
        max_safe_disk: float,
    ) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
        """Construct the proposed server list according to the scenario type and safety rules."""
        notes: List[str] = []
        warnings: List[str] = []
        n_base = len(baseline_servers)

        total_cpu_demand = sum(float(s["cpu_usage"]) for s in baseline_servers)
        total_ram_demand = sum(float(s["ram_usage"]) for s in baseline_servers)
        total_disk_demand = sum(float(s["disk_usage"]) for s in baseline_servers)
        total_net_demand = sum(float(s["network_mbps"]) for s in baseline_servers)

        # ------------------------------------------------------------------
        # 1. WORKLOAD CONSOLIDATION & 3. OVER-PROVISIONED REDUCTION
        # ------------------------------------------------------------------
        if scenario_type in (
            SCENARIO_WORKLOAD_CONSOLIDATION,
            SCENARIO_OVERPROVISIONED_REDUCTION,
        ):
            min_by_cpu = math.ceil(total_cpu_demand / max_safe_cpu) if total_cpu_demand > 0 else 1
            min_by_ram = math.ceil(total_ram_demand / max_safe_ram) if total_ram_demand > 0 else 1
            min_by_disk = (
                math.ceil(total_disk_demand / max_safe_disk)
                if total_disk_demand > 0
                else 1
            )
            ha_floor = min(n_base, self.safety_config.min_active_servers_for_ha)
            safe_minimum_servers = max(1, min_by_cpu, min_by_ram, min_by_disk, ha_floor)
            safe_minimum_servers = min(n_base, safe_minimum_servers)

            requested_target = proposed_changes.get("target_active_servers")
            decommission_count = proposed_changes.get("decommission_servers")

            if requested_target is not None:
                if isinstance(requested_target, bool) or not isinstance(requested_target, int) or requested_target < 1:
                    raise ScenarioSimulationError(
                        "Invalid 'target_active_servers': must be an integer >= 1."
                    )
                if requested_target > n_base:
                    raise ScenarioSimulationError(
                        f"Consolidation 'target_active_servers' ({requested_target}) cannot exceed baseline ({n_base})."
                    )
                target_count = requested_target
            elif decommission_count is not None:
                if isinstance(decommission_count, bool) or not isinstance(decommission_count, int) or decommission_count < 0:
                    raise ScenarioSimulationError(
                        "Invalid 'decommission_servers': must be a non-negative integer."
                    )
                if decommission_count >= n_base:
                    raise ScenarioSimulationError(
                        f"Cannot decommission all {n_base} servers while active workload exists."
                    )
                target_count = n_base - decommission_count
            else:
                target_count = safe_minimum_servers
                notes.append(
                    f"Automatically computed safe consolidated server count ({target_count} of {n_base}) "
                    f"respecting CPU (<={max_safe_cpu}%), RAM (<={max_safe_ram}%), Disk (<={max_safe_disk}%), "
                    f"and HA minimum ({ha_floor})."
                )

            if min_by_ram > min_by_cpu or min_by_disk > min_by_cpu:
                warnings.append(
                    f"Consolidation constrained by non-CPU resources: CPU alone would allow "
                    f"{min_by_cpu} server(s), but RAM/Disk require at least "
                    f"{max(min_by_ram, min_by_disk)} server(s)."
                )

            new_cpu = total_cpu_demand / target_count
            new_ram = total_ram_demand / target_count
            new_disk = total_disk_demand / target_count
            new_net = total_net_demand / target_count

            if new_cpu > 100.0 or new_ram > 100.0 or new_disk > 100.0:
                raise ScenarioSimulationError(
                    f"Insufficient physical capacity: consolidating {n_base} servers onto "
                    f"{target_count} server(s) results in impossible utilization > 100% "
                    f"(CPU={new_cpu:.1f}%, RAM={new_ram:.1f}%, Disk={new_disk:.1f}%)."
                )

            retained = [dict(s) for s in baseline_servers[:target_count]]
            for s in retained:
                s["cpu_usage"] = round(new_cpu, 4)
                s["ram_usage"] = round(new_ram, 4)
                s["disk_usage"] = round(new_disk, 4)
                s["network_mbps"] = round(new_net, 4)

            return retained, notes, warnings

        # ------------------------------------------------------------------
        # 2. SERVER RIGHTSIZING
        # ------------------------------------------------------------------
        if scenario_type == SCENARIO_SERVER_RIGHTSIZING:
            target_profile_name = proposed_changes.get(
                "target_hardware_profile",
                proposed_changes.get("target_server_type", "edge_micro"),
            )
            t_idle = proposed_changes.get("target_idle_power_watts")
            t_max = proposed_changes.get("target_max_power_watts")
            capacity_scale = float(proposed_changes.get("capacity_scale_factor", 0.5))
            if capacity_scale <= 0.0 or capacity_scale > 1.0:
                raise ScenarioSimulationError(
                    "Rightsizing 'capacity_scale_factor' must be in (0.0, 1.0]."
                )

            if t_idle is None or t_max is None:
                try:
                    t_prof = get_hardware_profile(
                        str(target_profile_name), custom_profiles=self._profiles
                    )
                except (KeyError, ValueError) as exc:
                    raise ScenarioSimulationError(str(exc)) from exc
                t_idle = t_prof.idle_power_watts if t_idle is None else t_idle
                t_max = t_prof.max_power_watts if t_max is None else t_max
                notes.append(
                    f"Rightsized servers to target profile '{t_prof.profile_name}' "
                    f"(idle={t_idle} W, max={t_max} W)."
                )

            t_idle_val = _validate_finite_num(t_idle, "target_idle_power_watts")
            t_max_val = _validate_finite_num(t_max, "target_max_power_watts")
            if t_idle_val < 0.0 or t_max_val < t_idle_val:
                raise ScenarioSimulationError(
                    f"Invalid target power profile: idle={t_idle_val}, max={t_max_val}."
                )

            rightsized: List[Dict[str, Any]] = []
            for s in baseline_servers:
                scaled_cpu = float(s["cpu_usage"]) / capacity_scale
                scaled_ram = float(s["ram_usage"]) / capacity_scale
                if scaled_cpu > 100.0 or scaled_ram > 100.0:
                    raise ScenarioSimulationError(
                        f"Insufficient capacity for rightsizing server '{s['server_id']}' "
                        f"with capacity_scale_factor={capacity_scale}: projected "
                        f"CPU={scaled_cpu:.1f}%, RAM={scaled_ram:.1f}% exceeds 100%."
                    )
                updated = dict(s)
                updated["cpu_usage"] = round(scaled_cpu, 4)
                updated["ram_usage"] = round(scaled_ram, 4)
                updated["idle_power_watts"] = t_idle_val
                updated["max_power_watts"] = t_max_val
                rightsized.append(updated)

            return rightsized, notes, warnings

        # ------------------------------------------------------------------
        # 4. CPU UTILIZATION OPTIMIZATION
        # ------------------------------------------------------------------
        if scenario_type == SCENARIO_CPU_OPTIMIZATION:
            cpu_reduction_pct = _validate_pct(
                proposed_changes.get("cpu_reduction_percent", 20.0),
                "cpu_reduction_percent",
            )
            optimized_cpu_servers: List[Dict[str, Any]] = []
            for s in baseline_servers:
                updated = dict(s)
                updated["cpu_usage"] = round(
                    max(0.0, float(s["cpu_usage"]) * (1.0 - cpu_reduction_pct / 100.0)),
                    4,
                )
                optimized_cpu_servers.append(updated)
            notes.append(
                f"Simulated {cpu_reduction_pct}% relative reduction in CPU utilization "
                "via algorithmic/scheduling optimization."
            )
            return optimized_cpu_servers, notes, warnings

        # ------------------------------------------------------------------
        # 5. MEMORY UTILIZATION OPTIMIZATION
        # ------------------------------------------------------------------
        if scenario_type == SCENARIO_MEMORY_OPTIMIZATION:
            ram_reduction_pct = _validate_pct(
                proposed_changes.get("ram_reduction_percent", 25.0),
                "ram_reduction_percent",
            )
            consolidate_after = bool(
                proposed_changes.get("consolidate_after_memory_optimization", False)
            )
            mem_servers: List[Dict[str, Any]] = []
            for s in baseline_servers:
                updated = dict(s)
                updated["ram_usage"] = round(
                    max(0.0, float(s["ram_usage"]) * (1.0 - ram_reduction_pct / 100.0)),
                    4,
                )
                mem_servers.append(updated)
            notes.append(
                f"Simulated {ram_reduction_pct}% relative reduction in RAM utilization."
            )
            if consolidate_after and n_base > 1:
                return self._build_proposed_fleet(
                    scenario_type=SCENARIO_WORKLOAD_CONSOLIDATION,
                    baseline_servers=mem_servers,
                    proposed_changes={},
                    max_safe_cpu=max_safe_cpu,
                    max_safe_ram=max_safe_ram,
                    max_safe_disk=max_safe_disk,
                )
            return mem_servers, notes, warnings

        # ------------------------------------------------------------------
        # 6. INFRASTRUCTURE CAPACITY PLANNING
        # ------------------------------------------------------------------
        growth_pct = _validate_finite_num(
            proposed_changes.get("workload_growth_percent", 25.0),
            "workload_growth_percent",
        )
        if growth_pct < -90.0:
            raise ScenarioSimulationError(
                "Invalid 'workload_growth_percent': cannot be less than -90%."
            )
        additional_servers = int(proposed_changes.get("additional_servers", 0))
        if isinstance(proposed_changes.get("additional_servers"), bool) or (
            n_base + additional_servers < 1
        ):
            raise ScenarioSimulationError(
                "Invalid 'additional_servers': total servers must remain >= 1."
            )

        growth_multiplier = 1.0 + (growth_pct / 100.0)
        new_total_servers = n_base + additional_servers
        new_cpu_avg = (total_cpu_demand * growth_multiplier) / new_total_servers
        new_ram_avg = (total_ram_demand * growth_multiplier) / new_total_servers
        new_disk_avg = (total_disk_demand * growth_multiplier) / new_total_servers
        new_net_avg = (total_net_demand * growth_multiplier) / new_total_servers

        if new_cpu_avg > 100.0 or new_ram_avg > 100.0 or new_disk_avg > 100.0:
            raise ScenarioSimulationError(
                f"Insufficient capacity for {growth_pct}% workload growth across "
                f"{new_total_servers} servers (projected CPU={new_cpu_avg:.1f}%, "
                f"RAM={new_ram_avg:.1f}%, Disk={new_disk_avg:.1f}% > 100%)."
            )

        template = baseline_servers[0]
        planned_servers = [
            {
                "server_id": f"server_{i + 1:03d}",
                "cpu_usage": round(new_cpu_avg, 4),
                "ram_usage": round(new_ram_avg, 4),
                "disk_usage": round(new_disk_avg, 4),
                "network_mbps": round(new_net_avg, 4),
                "idle_power_watts": template["idle_power_watts"],
                "max_power_watts": template["max_power_watts"],
            }
            for i in range(new_total_servers)
        ]
        notes.append(
            f"Simulated {growth_pct}% workload demand change across {new_total_servers} "
            f"active servers (delta servers: {additional_servers:+d})."
        )
        return planned_servers, notes, warnings


def simulate_scenario(
    payload: Mapping[str, Any],
    *,
    safety_config: Optional[CapacitySafetyConfig] = None,
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> Dict[str, Any]:
    """Convenience function to run a scenario simulation and return a JSON-ready dict."""
    simulator = ScenarioSimulator(
        safety_config=safety_config, custom_profiles=custom_profiles
    )
    return simulator.simulate(payload)


if __name__ == "__main__":
    example_scenario = {
        "scenario_type": "workload_consolidation",
        "scenario_name": "10-Server Consolidation What-If Analysis",
        "active_servers": 10,
        "cpu_usage": 15.0,
        "ram_usage": 30.0,
        "disk_usage": 25.0,
        "network_mbps": 15.0,
        "hardware_profile": "standard_rack",
        "duration_hours": 24.0,
        "pue": 1.4,
        "carbon_intensity": 0.45,
        "electricity_cost_per_kwh": 0.12,
    }
    sim_output = simulate_scenario(example_scenario)
    print(json.dumps(sim_output, indent=2))
