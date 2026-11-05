"""Emission factors, unit conversions, and pure mathematical formulas for carbon accounting.

Provides deterministic calculations for converting electrical energy (kWh) into
estimated carbon emissions (kg CO2e and g CO2e) under explicit PUE modes:
    - Mode A (`facility_included`): Energy already includes facility overhead; PUE is NOT applied.
    - Mode B (`it_only`): Energy represents IT equipment only; Facility Energy = IT Energy * PUE.
"""

from typing import Tuple, Union

CALCULATION_METHOD_ENERGY_CARBON: str = "energy_based_carbon_estimation"

ENERGY_SCOPE_IT_ONLY: str = "it_only"
ENERGY_SCOPE_FACILITY_INCLUDED: str = "facility_included"
SUPPORTED_ENERGY_SCOPES: Tuple[str, ...] = (
    ENERGY_SCOPE_IT_ONLY,
    ENERGY_SCOPE_FACILITY_INCLUDED,
)

PUE_MODE_A_FACILITY_INCLUDED: str = "mode_a_facility_overhead_included"
PUE_MODE_B_IT_ONLY_WITH_PUE: str = "mode_b_it_only_pue_applied"

GRAMS_PER_KILOGRAM: float = 1000.0


def compute_facility_energy_kwh(
    energy_kwh: float,
    energy_scope: str,
    pue: float = 1.0,
) -> Tuple[float, str]:
    """Compute facility-level electrical energy (kWh) based on the energy scope.

    Mode A (`facility_included`):
        The supplied `energy_kwh` already includes data-center facility overhead.
        PUE is NOT applied to prevent double-counting:
            Facility Energy = Energy

    Mode B (`it_only`):
        The supplied `energy_kwh` represents IT equipment consumption only:
            Facility Energy = IT Energy * PUE

    Args:
        energy_kwh: Input electrical energy consumption in kWh (>= 0).
        energy_scope: Either `'it_only'` (Mode B) or `'facility_included'` (Mode A).
        pue: Power Usage Effectiveness ratio (>= 1.0). Used only when
            `energy_scope == 'it_only'`.

    Returns:
        A tuple of `(facility_energy_kwh, pue_calculation_mode)`.

    Raises:
        ValueError: If `energy_scope` is not supported.
    """
    if energy_scope == ENERGY_SCOPE_FACILITY_INCLUDED:
        return float(energy_kwh), PUE_MODE_A_FACILITY_INCLUDED

    if energy_scope == ENERGY_SCOPE_IT_ONLY:
        return float(energy_kwh) * float(pue), PUE_MODE_B_IT_ONLY_WITH_PUE

    raise ValueError(
        f"Unsupported energy_scope '{energy_scope}'. "
        f"Supported scopes: {SUPPORTED_ENERGY_SCOPES}"
    )


def compute_carbon_emissions_kg(
    facility_energy_kwh: float,
    carbon_intensity_kg_per_kwh: float,
) -> float:
    """Calculate estimated carbon emissions in kilograms of CO2-equivalent (kg CO2e).

    Formula:
        Carbon Emissions (kg CO2e) = Facility Energy (kWh) * Carbon Intensity (kg CO2e/kWh)

    Args:
        facility_energy_kwh: Facility electrical energy consumption in kWh.
        carbon_intensity_kg_per_kwh: Grid carbon intensity in kg CO2e per kWh.

    Returns:
        Estimated carbon emissions in kg CO2e.
    """
    return float(facility_energy_kwh) * float(carbon_intensity_kg_per_kwh)


def convert_kg_to_grams(carbon_emissions_kg: float) -> Union[int, float]:
    """Convert carbon emissions from kilograms (kg CO2e) to grams (g CO2e).

    Formula:
        Carbon Emissions (g CO2e) = Carbon Emissions (kg CO2e) * 1000

    Returns an exact `int` when the rounded gram value has no fractional part
    (e.g., `147.0` -> `147`), or a `float` otherwise.

    Args:
        carbon_emissions_kg: Carbon emissions in kg CO2e.

    Returns:
        Carbon emissions in grams (g CO2e).
    """
    grams = round(float(carbon_emissions_kg) * GRAMS_PER_KILOGRAM, 10)
    if grams.is_integer():
        return int(grams)
    return grams
