"""Baseline infrastructure state builder for scenario simulation (`optimization.scenarios.baseline`).

Constructs a validated baseline infrastructure snapshot—including server count,
average/peak CPU, RAM, disk, and network utilization, estimated IT and facility
energy consumption (kWh), carbon emissions (kg CO2e), and optional electricity
cost—by reusing `optimization.energy` and `optimization.carbon`.
"""

from pathlib import Path
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.carbon.calculator import calculate_fleet_carbon_emissions
from optimization.energy.estimator import estimate_fleet_energy
from optimization.energy.hardware_profiles import HardwarePowerProfile


def build_baseline_state(
    servers: Iterable[Mapping[str, Any]],
    *,
    duration_hours: float = 1.0,
    pue: float = 1.0,
    carbon_intensity: float = 0.7,
    region: str = "example_region",
    energy_scope: str = "it_only",
    electricity_cost_per_kwh: Optional[float] = None,
    fallback_server_type: Optional[str] = None,
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> Dict[str, Any]:
    """Compute baseline fleet utilization, energy, carbon, and optional cost metrics.

    Args:
        servers: Non-empty iterable of validated server dictionaries.
        duration_hours: Simulation window duration in hours (> 0).
        pue: Data-center Power Usage Effectiveness (>= 1.0).
        carbon_intensity: Grid carbon intensity in kg CO2e/kWh (>= 0).
        region: Region identifier.
        energy_scope: `'it_only'` or `'facility_included'`.
        electricity_cost_per_kwh: Optional electricity tariff per kWh (>= 0).
        fallback_server_type: Optional fallback hardware profile name.
        custom_profiles: Optional custom hardware power profiles.

    Returns:
        Dictionary summarizing the baseline fleet state.
    """
    server_list: List[Mapping[str, Any]] = list(servers)
    count = len(server_list)

    fleet_energy = estimate_fleet_energy(
        server_list,
        default_duration_hours=duration_hours,
        fallback_server_type=fallback_server_type,
        default_data_source="simulated_baseline",
        custom_profiles=custom_profiles,
    )

    carbon_inputs = [
        {
            "server_id": r["server_id"],
            "energy_kwh": r["energy_kwh"],
            "carbon_intensity": carbon_intensity,
            "region": region,
            "energy_scope": energy_scope,
            "pue": pue if energy_scope == "it_only" else 1.0,
            "data_source": "simulated_baseline",
        }
        for r in fleet_energy["servers"]
    ]
    fleet_carbon = calculate_fleet_carbon_emissions(
        carbon_inputs,
        default_carbon_intensity=carbon_intensity,
        default_region=region,
        default_energy_scope=energy_scope,
        default_pue=pue if energy_scope == "it_only" else None,
        default_data_source="simulated_baseline",
    )

    avg_cpu = round(sum(float(s["cpu_usage"]) for s in server_list) / count, 4)
    avg_ram = round(sum(float(s["ram_usage"]) for s in server_list) / count, 4)
    avg_disk = round(
        sum(float(s.get("disk_usage", 0.0)) for s in server_list) / count, 4
    )
    avg_net = round(
        sum(float(s.get("network_mbps", 0.0)) for s in server_list) / count, 4
    )

    facility_energy_kwh = fleet_carbon["total_facility_energy_kwh"]
    estimated_cost = (
        round(facility_energy_kwh * electricity_cost_per_kwh, 6)
        if electricity_cost_per_kwh is not None
        else None
    )

    return {
        "active_servers": count,
        "average_cpu_utilization_percent": avg_cpu,
        "average_ram_utilization_percent": avg_ram,
        "average_disk_utilization_percent": avg_disk,
        "average_network_mbps": avg_net,
        "it_energy_kwh": fleet_energy["total_energy_kwh"],
        "facility_energy_kwh": facility_energy_kwh,
        "total_power_watts": fleet_energy["total_estimated_power_watts"],
        "carbon_emissions_kg": fleet_carbon["total_carbon_emissions_kg"],
        "carbon_emissions_g": fleet_carbon["total_carbon_emissions_g"],
        "estimated_electricity_cost": estimated_cost,
        "duration_hours": duration_hours,
        "pue": pue,
        "carbon_intensity": carbon_intensity,
        "energy_scope": energy_scope,
        "per_server_energy": fleet_energy["servers"],
        "per_server_carbon": fleet_carbon["resources"],
        "is_estimated": True,
    }
