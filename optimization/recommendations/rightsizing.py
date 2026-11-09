"""Right-sizing scenario savings estimation for over-provisioned resources.

Integrates with `optimization.energy.estimator` and `optimization.carbon.calculator`
ONLY when explicit baseline and target hardware power assumptions are provided.
Never invents energy or carbon savings when hardware parameters are absent.
"""

from pathlib import Path
import sys
from typing import Any, Dict, Optional, Tuple

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.carbon.calculator import calculate_carbon_emissions
from optimization.energy.estimator import estimate_energy


def estimate_rightsizing_scenario_savings(
    *,
    server_id: str,
    cpu_usage: float,
    baseline_idle_watts: Optional[float] = None,
    baseline_max_watts: Optional[float] = None,
    target_idle_watts: Optional[float] = None,
    target_max_watts: Optional[float] = None,
    duration_hours: float = 1.0,
    carbon_intensity: Optional[float] = None,
    region: str = "example_region",
    energy_scope: str = "it_only",
    pue: float = 1.0,
    data_source: str = "simulated",
) -> Tuple[Optional[float], Optional[float], Optional[Dict[str, Any]]]:
    """Calculate defensible scenario-based energy (kWh) and carbon (kg CO2e) savings.

    Savings are computed ONLY if both baseline (`baseline_idle_watts`,
    `baseline_max_watts`) and target (`target_idle_watts`, `target_max_watts`)
    power specifications are explicitly provided. Otherwise, returns `(None, None, None)`
    to adhere to the strict rule against inventing savings.

    Args:
        server_id: Unique server identifier.
        cpu_usage: Observed average CPU utilization percentage (0-100).
        baseline_idle_watts: Current server idle power (W), if known.
        baseline_max_watts: Current server max power (W), if known.
        target_idle_watts: Proposed rightsized server idle power (W), if known.
        target_max_watts: Proposed rightsized server max power (W), if known.
        duration_hours: Evaluation window in hours (default 1.0).
        carbon_intensity: Optional grid carbon intensity (kg CO2e/kWh).
        region: Grid region identifier.
        energy_scope: `'it_only'` or `'facility_included'`.
        pue: Power Usage Effectiveness (>= 1.0).
        data_source: Data origin label.

    Returns:
        Tuple of `(estimated_energy_saving_kwh, estimated_carbon_saving_kg, scenario_details)`.
        Values are `None` when savings cannot be reliably calculated.
    """
    if (
        baseline_idle_watts is None
        or baseline_max_watts is None
        or target_idle_watts is None
        or target_max_watts is None
    ):
        return None, None, None

    baseline_energy = estimate_energy(
        server_id=server_id,
        cpu_usage=cpu_usage,
        idle_power_watts=baseline_idle_watts,
        max_power_watts=baseline_max_watts,
        duration_hours=duration_hours,
        data_source=data_source,
    )

    # When rightsizing to a smaller capacity server, relative CPU utilization may
    # scale proportionally to the max power capacity ratio (capped at 100%).
    capacity_ratio = (
        baseline_max_watts / target_max_watts if target_max_watts > 0 else 1.0
    )
    projected_target_cpu = min(100.0, cpu_usage * max(1.0, capacity_ratio))

    target_energy = estimate_energy(
        server_id=server_id,
        cpu_usage=projected_target_cpu,
        idle_power_watts=target_idle_watts,
        max_power_watts=target_max_watts,
        duration_hours=duration_hours,
        data_source="scenario_estimate",
    )

    energy_saving_kwh = round(
        baseline_energy["energy_kwh"] - target_energy["energy_kwh"], 10
    )
    if energy_saving_kwh <= 0.0:
        return None, None, None

    carbon_saving_kg: Optional[float] = None
    if carbon_intensity is not None:
        carbon_res = calculate_carbon_emissions(
            server_id=server_id,
            energy_kwh=energy_saving_kwh,
            carbon_intensity=carbon_intensity,
            region=region,
            energy_scope=energy_scope,
            pue=pue,
            data_source="scenario_estimate",
        )
        carbon_saving_kg = carbon_res["carbon_emissions_kg"]

    scenario_details = {
        "estimation_basis": "scenario_estimate_not_guaranteed_saving",
        "baseline_energy_kwh": baseline_energy["energy_kwh"],
        "target_energy_kwh": target_energy["energy_kwh"],
        "projected_target_cpu_usage": round(projected_target_cpu, 4),
        "duration_hours": duration_hours,
        "is_scenario_estimate": True,
    }
    return energy_saving_kwh, carbon_saving_kg, scenario_details
