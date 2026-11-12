"""GreenOps Carbon Emission Calculator (`optimization.carbon`).

Provides modular, validated, and deterministic calculation of estimated carbon
emissions (kg CO2e and g CO2e) from electrical energy consumption (kWh),
configurable regional grid carbon intensity, and explicit PUE handling.
"""

from .calculator import (
    CarbonCalculationError,
    CarbonCalculationInput,
    CarbonCalculationResult,
    CarbonCalculator,
    FleetCarbonCalculationResult,
    calculate_carbon_emissions,
    calculate_fleet_carbon_emissions,
    compare_carbon_scenarios,
    validate_carbon_input,
)
from .emission_factors import (
    CALCULATION_METHOD_ENERGY_CARBON,
    ENERGY_SCOPE_FACILITY_INCLUDED,
    ENERGY_SCOPE_IT_ONLY,
    GRAMS_PER_KILOGRAM,
    PUE_MODE_A_FACILITY_INCLUDED,
    PUE_MODE_B_IT_ONLY_WITH_PUE,
    SUPPORTED_ENERGY_SCOPES,
    compute_carbon_emissions_kg,
    compute_facility_energy_kwh,
    convert_kg_to_grams,
)
from .regional_factors import (
    ILLUSTRATIVE_REGIONAL_FACTORS,
    RegionalCarbonFactor,
    get_regional_carbon_factor,
)

__all__ = [
    "CALCULATION_METHOD_ENERGY_CARBON",
    "CarbonCalculationError",
    "CarbonCalculationInput",
    "CarbonCalculationResult",
    "CarbonCalculator",
    "ENERGY_SCOPE_FACILITY_INCLUDED",
    "ENERGY_SCOPE_IT_ONLY",
    "FleetCarbonCalculationResult",
    "GRAMS_PER_KILOGRAM",
    "ILLUSTRATIVE_REGIONAL_FACTORS",
    "PUE_MODE_A_FACILITY_INCLUDED",
    "PUE_MODE_B_IT_ONLY_WITH_PUE",
    "RegionalCarbonFactor",
    "SUPPORTED_ENERGY_SCOPES",
    "calculate_carbon_emissions",
    "calculate_fleet_carbon_emissions",
    "compare_carbon_scenarios",
    "compute_carbon_emissions_kg",
    "compute_facility_energy_kwh",
    "convert_kg_to_grams",
    "get_regional_carbon_factor",
    "validate_carbon_input",
]
