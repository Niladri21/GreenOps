"""Scenario comparison and sustainability impact delta calculations (`optimization.scenarios.comparison`).

Computes side-by-side differences between baseline and proposed infrastructure
states, including energy savings (kWh & %), carbon reduction (kg/g & %),
potential electricity cost savings, server count reduction, and capacity headroom.
"""

from typing import Any, Dict, Optional


def compare_baseline_and_proposed(
    baseline: Dict[str, Any],
    proposed: Dict[str, Any],
    *,
    electricity_cost_per_kwh: Optional[float] = None,
) -> Dict[str, Any]:
    """Calculate sustainability, capacity, and cost deltas between baseline and proposed states.

    Args:
        baseline: Baseline state dictionary produced by `build_baseline_state`.
        proposed: Proposed state dictionary produced by the scenario simulator.
        electricity_cost_per_kwh: Optional electricity cost per kWh (>= 0).

    Returns:
        Structured dictionary of scenario savings and utilization deltas.
    """
    base_it_kwh = float(baseline["it_energy_kwh"])
    prop_it_kwh = float(proposed["it_energy_kwh"])
    base_fac_kwh = float(baseline["facility_energy_kwh"])
    prop_fac_kwh = float(proposed["facility_energy_kwh"])

    it_energy_saving_kwh = round(base_it_kwh - prop_it_kwh, 10)
    facility_energy_saving_kwh = round(base_fac_kwh - prop_fac_kwh, 10)

    energy_saving_pct = (
        round((facility_energy_saving_kwh / base_fac_kwh) * 100.0, 4)
        if base_fac_kwh > 0.0
        else 0.0
    )

    base_carbon_kg = float(baseline["carbon_emissions_kg"])
    prop_carbon_kg = float(proposed["carbon_emissions_kg"])
    carbon_reduction_kg = round(base_carbon_kg - prop_carbon_kg, 10)
    carbon_reduction_g = round(carbon_reduction_kg * 1000.0, 6)
    if carbon_reduction_g.is_integer():
        carbon_reduction_g = int(carbon_reduction_g)

    carbon_reduction_pct = (
        round((carbon_reduction_kg / base_carbon_kg) * 100.0, 4)
        if base_carbon_kg > 0.0
        else 0.0
    )

    cost_saving: Optional[float] = None
    if electricity_cost_per_kwh is not None:
        cost_saving = round(facility_energy_saving_kwh * electricity_cost_per_kwh, 6)

    base_servers = int(baseline["active_servers"])
    prop_servers = int(proposed["active_servers"])
    servers_consolidated = max(0, base_servers - prop_servers)

    return {
        "current_it_energy_kwh": base_it_kwh,
        "proposed_it_energy_kwh": prop_it_kwh,
        "it_energy_savings_kwh": it_energy_saving_kwh,
        "current_facility_energy_kwh": base_fac_kwh,
        "proposed_facility_energy_kwh": prop_fac_kwh,
        "energy_savings_kwh": facility_energy_saving_kwh,
        "energy_savings_percent": energy_saving_pct,
        "current_carbon_emissions_kg": base_carbon_kg,
        "proposed_carbon_emissions_kg": prop_carbon_kg,
        "carbon_reduction_kg": carbon_reduction_kg,
        "carbon_reduction_g": carbon_reduction_g,
        "carbon_reduction_percent": carbon_reduction_pct,
        "potential_electricity_cost_savings": cost_saving,
        "servers_consolidated_or_decommissioned": servers_consolidated,
        "baseline_active_servers": base_servers,
        "proposed_active_servers": prop_servers,
        "is_simulated_projection": True,
        "is_guaranteed_saving": False,
    }
