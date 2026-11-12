"""GreenOps Energy Estimation Engine (`optimization.energy`).

Provides modular, validated, and deterministic estimation of server electrical
power (watts) and energy consumption (kWh) from CPU utilization and configurable
hardware power profiles.
"""

from .cloud_energy import apply_pue_overhead
from .estimator import (
    EnergyEstimationError,
    EnergyEstimationInput,
    EnergyEstimationResult,
    EnergyEstimator,
    FleetEnergyEstimationResult,
    estimate_energy,
    estimate_fleet_energy,
    validate_energy_input,
)
from .hardware_profiles import (
    DEFAULT_HARDWARE_PROFILES,
    HardwarePowerProfile,
    get_hardware_profile,
)
from .power_models import (
    CALCULATION_METHOD_LINEAR_CPU,
    calculate_energy_kwh,
    calculate_linear_power_watts,
    cpu_percentage_to_fraction,
)

__all__ = [
    "CALCULATION_METHOD_LINEAR_CPU",
    "DEFAULT_HARDWARE_PROFILES",
    "EnergyEstimationError",
    "EnergyEstimationInput",
    "EnergyEstimationResult",
    "EnergyEstimator",
    "FleetEnergyEstimationResult",
    "HardwarePowerProfile",
    "apply_pue_overhead",
    "calculate_energy_kwh",
    "calculate_linear_power_watts",
    "cpu_percentage_to_fraction",
    "estimate_energy",
    "estimate_fleet_energy",
    "get_hardware_profile",
    "validate_energy_input",
]
