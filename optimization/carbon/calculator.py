"""Carbon emissions calculator from energy consumption and carbon intensity.

Converts estimated electrical energy consumption (kWh) into estimated carbon
emissions (kg CO2e and g CO2e) using configurable grid carbon intensity and
strict PUE scope handling. Supports single servers, multi-resource fleets, and
baseline-vs-optimized scenario carbon comparisons.

PUE Handling Modes:
    - Mode A (`energy_scope == "facility_included"`):
        Energy already includes data-center facility overhead.
        `facility_energy_kwh = energy_kwh` (PUE is NEVER applied twice).
    - Mode B (`energy_scope == "it_only"`):
        Energy represents IT equipment consumption only.
        `facility_energy_kwh = energy_kwh * pue` (where PUE >= 1.0, default 1.0).
"""

import json
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

try:
    from .emission_factors import (
        CALCULATION_METHOD_ENERGY_CARBON,
        ENERGY_SCOPE_FACILITY_INCLUDED,
        ENERGY_SCOPE_IT_ONLY,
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
except ImportError:
    from emission_factors import (  # type: ignore[no-redef]
        CALCULATION_METHOD_ENERGY_CARBON,
        ENERGY_SCOPE_FACILITY_INCLUDED,
        ENERGY_SCOPE_IT_ONLY,
        SUPPORTED_ENERGY_SCOPES,
        compute_carbon_emissions_kg,
        compute_facility_energy_kwh,
        convert_kg_to_grams,
    )
    from regional_factors import (  # type: ignore[no-redef]
        ILLUSTRATIVE_REGIONAL_FACTORS,
        RegionalCarbonFactor,
        get_regional_carbon_factor,
    )


class CarbonCalculationError(ValueError):
    """Raised when carbon emission calculation inputs fail validation."""


class CarbonCalculationInput(BaseModel):
    """Validated input model for carbon emission calculation (FastAPI-compatible)."""

    model_config = ConfigDict(extra="forbid")

    server_id: str = Field(..., description="Unique identifier of the server.")
    energy_kwh: float = Field(
        ..., description="Electrical energy consumption in kWh (>= 0)."
    )
    carbon_intensity: float = Field(
        ..., description="Grid carbon intensity in kg CO2e/kWh (>= 0)."
    )
    region: str = Field(..., description="Region or grid zone identifier.")
    energy_scope: str = Field(
        default=ENERGY_SCOPE_IT_ONLY,
        description="Energy boundary: 'it_only' (Mode B) or 'facility_included' (Mode A).",
    )
    pue: float = Field(
        default=1.0,
        description="Power Usage Effectiveness ratio (>= 1.0).",
    )
    data_source: str = Field(
        default="simulated",
        description="Source label for the telemetry/energy input.",
    )


class CarbonCalculationResult(BaseModel):
    """Structured JSON-compatible output of the Carbon Emission Calculator."""

    model_config = ConfigDict(extra="forbid")

    server_id: str = Field(..., description="Unique identifier of the server.")
    energy_kwh: float = Field(
        ..., description="Input electrical energy consumption in kWh."
    )
    facility_energy_kwh: float = Field(
        ...,
        description=(
            "Total facility electrical energy in kWh (equals energy_kwh * pue "
            "for 'it_only', or energy_kwh for 'facility_included')."
        ),
    )
    carbon_intensity: float = Field(
        ..., description="Grid carbon intensity in kg CO2e/kWh."
    )
    carbon_emissions_kg: float = Field(
        ..., description="Estimated carbon emissions in kilograms (kg CO2e)."
    )
    carbon_emissions_g: Union[int, float] = Field(
        ..., description="Estimated carbon emissions in grams (g CO2e)."
    )
    region: str = Field(..., description="Region or grid zone identifier.")
    calculation_method: str = Field(
        default=CALCULATION_METHOD_ENERGY_CARBON,
        description="Identifier of the carbon calculation methodology.",
    )
    energy_scope: str = Field(
        ...,
        description=(
            "Applied energy boundary mode: 'it_only' (Mode B: PUE applied) or "
            "'facility_included' (Mode A: facility overhead already included)."
        ),
    )
    data_source: str = Field(
        default="simulated",
        description="Origin of the input data.",
    )
    is_estimated: bool = Field(
        default=True,
        description="Always True to clearly label outputs as estimated emissions.",
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return self.model_dump()


class FleetCarbonCalculationResult(BaseModel):
    """Aggregated carbon emissions output across multiple infrastructure resources."""

    model_config = ConfigDict(extra="forbid")

    resource_count: int = Field(..., description="Number of servers/resources evaluated.")
    total_energy_kwh: float = Field(
        ..., description="Sum of input electrical energy in kWh."
    )
    total_facility_energy_kwh: float = Field(
        ..., description="Sum of PUE-adjusted facility electrical energy in kWh."
    )
    total_carbon_emissions_kg: float = Field(
        ..., description="Total estimated carbon emissions in kg CO2e."
    )
    total_carbon_emissions_g: Union[int, float] = Field(
        ..., description="Total estimated carbon emissions in g CO2e."
    )
    average_carbon_emissions_kg_per_server: float = Field(
        ..., description="Mean carbon emissions per resource in kg CO2e."
    )
    resources: List[Dict[str, Any]] = Field(
        ..., description="Per-server carbon emission calculation results."
    )
    assumptions: List[str] = Field(
        ..., description="Explicit carbon accounting assumptions."
    )
    calculation_method: str = Field(
        default=CALCULATION_METHOD_ENERGY_CARBON,
        description="Identifier of the carbon calculation methodology.",
    )
    is_estimated: bool = Field(
        default=True,
        description="Always True to clearly label outputs as estimated emissions.",
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return self.model_dump()


def _validate_finite_number(value: Any, field_name: str) -> float:
    """Validate that `value` is a finite int or float (rejecting None, bool, NaN, inf)."""
    if value is None:
        raise CarbonCalculationError(f"Missing required input: '{field_name}'.")

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CarbonCalculationError(
            f"Invalid data type for '{field_name}': expected int or float, "
            f"got {type(value).__name__}."
        )

    numeric_value = float(value)
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        raise CarbonCalculationError(
            f"Invalid value for '{field_name}': must be a finite number (not NaN or infinite)."
        )

    return numeric_value


def _validate_non_empty_str(value: Any, field_name: str) -> str:
    """Validate that `value` is a non-empty string."""
    if value is None:
        raise CarbonCalculationError(f"Missing required input: '{field_name}'.")
    if not isinstance(value, str):
        raise CarbonCalculationError(
            f"Invalid data type for '{field_name}': expected str, got {type(value).__name__}."
        )
    cleaned = value.strip()
    if not cleaned:
        raise CarbonCalculationError(
            f"Invalid '{field_name}': must be a non-empty string."
        )
    return cleaned


def validate_carbon_input(
    *,
    server_id: Any,
    energy_kwh: Any,
    carbon_intensity: Any = None,
    region: Any = "example_region",
    energy_scope: Any = ENERGY_SCOPE_IT_ONLY,
    pue: Any = None,
    data_source: Any = "simulated",
    custom_regions: Optional[Dict[str, RegionalCarbonFactor]] = None,
) -> CarbonCalculationInput:
    """Validate all inputs for the carbon emission calculator before computation.

    Handles:
        - Missing inputs (None)
        - Invalid data types (strings for numbers, booleans, lists, etc.)
        - NaN and infinite values
        - Negative energy consumption
        - Negative carbon intensity
        - Zero, negative, < 1.0, or invalid PUE
        - Prevention of double PUE application when `energy_scope == 'facility_included'`
        - Unsupported energy scope
        - Invalid regional configuration

    Args:
        server_id: Unique server identifier string.
        energy_kwh: Electrical energy consumption in kWh (>= 0).
        carbon_intensity: Grid carbon intensity in kg CO2e/kWh (>= 0). If None,
            resolved via `region` from `custom_regions` or `ILLUSTRATIVE_REGIONAL_FACTORS`.
        region: Region identifier string.
        energy_scope: Either `'it_only'` (Mode B) or `'facility_included'` (Mode A).
        pue: Optional Power Usage Effectiveness (>= 1.0). Defaults to 1.0.
            If `energy_scope == 'facility_included'` and `pue` is explicitly set to
            a value > 1.0, raises `CarbonCalculationError` to prevent double PUE application.
        data_source: Source descriptor string (defaults to "simulated").
        custom_regions: Optional dictionary of custom `RegionalCarbonFactor` entries.

    Returns:
        A validated `CarbonCalculationInput` object.

    Raises:
        CarbonCalculationError: If any validation check fails.
    """
    cleaned_server_id = _validate_non_empty_str(server_id, "server_id")
    cleaned_region = _validate_non_empty_str(region, "region")
    cleaned_source = _validate_non_empty_str(data_source, "data_source")
    cleaned_scope = _validate_non_empty_str(energy_scope, "energy_scope")

    if cleaned_scope not in SUPPORTED_ENERGY_SCOPES:
        raise CarbonCalculationError(
            f"Unsupported 'energy_scope' ('{cleaned_scope}'). "
            f"Supported scopes are: {SUPPORTED_ENERGY_SCOPES}."
        )

    energy_val = _validate_finite_number(energy_kwh, "energy_kwh")
    if energy_val < 0.0:
        raise CarbonCalculationError(
            f"Invalid 'energy_kwh' ({energy_val}): energy consumption cannot be negative."
        )

    # Resolve or validate carbon_intensity
    if carbon_intensity is None:
        try:
            regional_factor = get_regional_carbon_factor(
                cleaned_region, custom_regions=custom_regions
            )
            intensity_val = regional_factor.carbon_intensity
        except (KeyError, ValueError, TypeError) as exc:
            raise CarbonCalculationError(str(exc)) from exc
    else:
        if custom_regions is not None and not isinstance(custom_regions, dict):
            raise CarbonCalculationError(
                "Invalid regional configuration: 'custom_regions' must be a dict."
            )
        intensity_val = _validate_finite_number(carbon_intensity, "carbon_intensity")

    if intensity_val < 0.0:
        raise CarbonCalculationError(
            f"Invalid 'carbon_intensity' ({intensity_val}): carbon intensity cannot be negative."
        )

    # Validate PUE and prevent double PUE application in Mode A ('facility_included')
    if pue is None:
        pue_val = 1.0
    else:
        pue_val = _validate_finite_number(pue, "pue")
        if pue_val < 1.0:
            raise CarbonCalculationError(
                f"Invalid 'pue' ({pue_val}): PUE must be greater than or equal to 1.0."
            )
        if cleaned_scope == ENERGY_SCOPE_FACILITY_INCLUDED and pue_val > 1.0:
            raise CarbonCalculationError(
                f"Double PUE application prevented: 'energy_scope' is "
                f"'{ENERGY_SCOPE_FACILITY_INCLUDED}' (energy already includes facility "
                f"overhead), so PUE > 1.0 (got pue={pue_val}) must not be applied again."
            )

    return CarbonCalculationInput(
        server_id=cleaned_server_id,
        energy_kwh=energy_val,
        carbon_intensity=intensity_val,
        region=cleaned_region,
        energy_scope=cleaned_scope,
        pue=pue_val,
        data_source=cleaned_source,
    )


def _compute_from_validated_input(
    validated: CarbonCalculationInput,
) -> CarbonCalculationResult:
    """Execute deterministic carbon math on validated inputs."""
    raw_facility_energy_kwh, _ = compute_facility_energy_kwh(
        energy_kwh=validated.energy_kwh,
        energy_scope=validated.energy_scope,
        pue=validated.pue,
    )
    raw_emissions_kg = compute_carbon_emissions_kg(
        facility_energy_kwh=raw_facility_energy_kwh,
        carbon_intensity_kg_per_kwh=validated.carbon_intensity,
    )

    facility_energy_kwh = round(raw_facility_energy_kwh, 10)
    carbon_emissions_kg = round(raw_emissions_kg, 10)
    carbon_emissions_g = convert_kg_to_grams(carbon_emissions_kg)

    return CarbonCalculationResult(
        server_id=validated.server_id,
        energy_kwh=round(validated.energy_kwh, 10),
        facility_energy_kwh=facility_energy_kwh,
        carbon_intensity=round(validated.carbon_intensity, 10),
        carbon_emissions_kg=carbon_emissions_kg,
        carbon_emissions_g=carbon_emissions_g,
        region=validated.region,
        calculation_method=CALCULATION_METHOD_ENERGY_CARBON,
        energy_scope=validated.energy_scope,
        data_source=validated.data_source,
        is_estimated=True,
    )


def calculate_carbon_emissions(
    payload: Optional[Mapping[str, Any]] = None,
    *,
    server_id: Any = None,
    energy_kwh: Any = None,
    carbon_intensity: Any = None,
    region: Any = None,
    energy_scope: Any = None,
    pue: Any = None,
    data_source: Any = None,
    custom_regions: Optional[Dict[str, RegionalCarbonFactor]] = None,
) -> Dict[str, Any]:
    """Calculate estimated carbon emissions from energy consumption and carbon intensity.

    Supports both a dictionary payload (matching the JSON specification or chaining
    from `optimization.energy.estimator`) and explicit keyword arguments.
    """
    if payload is not None:
        if not isinstance(payload, Mapping):
            raise CarbonCalculationError(
                f"Invalid payload type: expected dict or Mapping, got {type(payload).__name__}."
            )
        if "server_id" in payload and server_id is None:
            server_id = payload["server_id"]
        if "energy_kwh" in payload and energy_kwh is None:
            energy_kwh = payload["energy_kwh"]
        if "carbon_intensity" in payload and carbon_intensity is None:
            carbon_intensity = payload["carbon_intensity"]
        if "region" in payload and region is None:
            region = payload["region"]
        if "energy_scope" in payload and energy_scope is None:
            energy_scope = payload["energy_scope"]
        if "pue" in payload and pue is None:
            pue = payload["pue"]
        if "data_source" in payload and data_source is None:
            data_source = payload["data_source"]

    effective_region = "example_region" if region is None else region
    effective_scope = ENERGY_SCOPE_IT_ONLY if energy_scope is None else energy_scope
    effective_source = "simulated" if data_source is None else data_source

    validated = validate_carbon_input(
        server_id=server_id,
        energy_kwh=energy_kwh,
        carbon_intensity=carbon_intensity,
        region=effective_region,
        energy_scope=effective_scope,
        pue=pue,
        data_source=effective_source,
        custom_regions=custom_regions,
    )
    result = _compute_from_validated_input(validated)
    return result.to_dict()


def calculate_fleet_carbon_emissions(
    resources: Iterable[Mapping[str, Any]],
    *,
    default_carbon_intensity: Optional[float] = None,
    default_region: str = "example_region",
    default_energy_scope: str = ENERGY_SCOPE_IT_ONLY,
    default_pue: Optional[float] = None,
    default_data_source: str = "simulated",
    custom_regions: Optional[Dict[str, RegionalCarbonFactor]] = None,
) -> Dict[str, Any]:
    """Calculate per-resource and total carbon emissions across multiple servers/resources.

    Args:
        resources: Non-empty iterable of resource dicts containing `server_id` and `energy_kwh`.
        default_carbon_intensity: Optional default grid carbon intensity (kg CO2e/kWh).
        default_region: Default region identifier when omitted per resource.
        default_energy_scope: Default energy scope (`'it_only'` or `'facility_included'`).
        default_pue: Optional default PUE ratio (>= 1.0) applied when `energy_scope == 'it_only'`.
        default_data_source: Default `data_source` label.
        custom_regions: Optional dictionary of custom `RegionalCarbonFactor` entries.

    Returns:
        JSON-serializable dictionary representing `FleetCarbonCalculationResult`.

    Raises:
        CarbonCalculationError: If `resources` is empty or any resource fails validation.
    """
    if not isinstance(resources, Iterable) or isinstance(
        resources, (str, bytes, Mapping)
    ):
        raise CarbonCalculationError(
            "Invalid 'resources': expected a non-empty list or iterable of resource dicts."
        )

    resource_list = list(resources)
    if not resource_list:
        raise CarbonCalculationError(
            "Invalid 'resources': resource list cannot be empty."
        )

    per_resource_results: List[Dict[str, Any]] = []
    for idx, item in enumerate(resource_list):
        if not isinstance(item, Mapping):
            raise CarbonCalculationError(
                f"Invalid resource entry at index {idx}: expected dict, got {type(item).__name__}."
            )
        scope = item.get("energy_scope", default_energy_scope)
        # Only pass default_pue if scope is 'it_only' and item doesn't specify pue
        item_pue = item.get(
            "pue",
            default_pue if scope == ENERGY_SCOPE_IT_ONLY else None,
        )
        res = calculate_carbon_emissions(
            item,
            carbon_intensity=item.get("carbon_intensity", default_carbon_intensity),
            region=item.get("region", default_region),
            energy_scope=scope,
            pue=item_pue,
            data_source=item.get("data_source", default_data_source),
            custom_regions=custom_regions,
        )
        per_resource_results.append(res)

    count = len(per_resource_results)
    total_energy = round(sum(r["energy_kwh"] for r in per_resource_results), 10)
    total_facility_energy = round(
        sum(r["facility_energy_kwh"] for r in per_resource_results), 10
    )
    total_carbon_kg = round(
        sum(r["carbon_emissions_kg"] for r in per_resource_results), 10
    )
    total_carbon_g = convert_kg_to_grams(total_carbon_kg)
    avg_carbon_kg = round(total_carbon_kg / count, 10)

    fleet_result = FleetCarbonCalculationResult(
        resource_count=count,
        total_energy_kwh=total_energy,
        total_facility_energy_kwh=total_facility_energy,
        total_carbon_emissions_kg=total_carbon_kg,
        total_carbon_emissions_g=total_carbon_g,
        average_carbon_emissions_kg_per_server=avg_carbon_kg,
        resources=per_resource_results,
        assumptions=[
            "Carbon emissions (kg CO2e) = Facility Energy (kWh) * Grid Carbon Intensity (kg CO2e/kWh).",
            "PUE is applied once when energy_scope == 'it_only', and never applied again when energy_scope == 'facility_included'.",
            "All carbon outputs are model-based estimates (is_estimated=True).",
        ],
        calculation_method=CALCULATION_METHOD_ENERGY_CARBON,
        is_estimated=True,
    )
    return fleet_result.to_dict()


def compare_carbon_scenarios(
    baseline_carbon: Mapping[str, Any],
    proposed_carbon: Mapping[str, Any],
) -> Dict[str, Any]:
    """Compare baseline and proposed carbon calculation outputs (single server or fleet).

    Accepts outputs from either `calculate_carbon_emissions` or
    `calculate_fleet_carbon_emissions`.

    Args:
        baseline_carbon: Baseline carbon result dictionary.
        proposed_carbon: Proposed/optimized carbon result dictionary.

    Returns:
        Dictionary with baseline, proposed, absolute reduction (kg/g), and
        percentage reduction metrics, marked with `is_simulated=True`.
    """
    if not isinstance(baseline_carbon, Mapping) or not isinstance(
        proposed_carbon, Mapping
    ):
        raise CarbonCalculationError(
            "Both 'baseline_carbon' and 'proposed_carbon' must be mapping/dict objects."
        )

    base_kg_raw = baseline_carbon.get(
        "total_carbon_emissions_kg", baseline_carbon.get("carbon_emissions_kg")
    )
    prop_kg_raw = proposed_carbon.get(
        "total_carbon_emissions_kg", proposed_carbon.get("carbon_emissions_kg")
    )
    base_energy_raw = baseline_carbon.get(
        "total_facility_energy_kwh",
        baseline_carbon.get("facility_energy_kwh", baseline_carbon.get("energy_kwh")),
    )
    prop_energy_raw = proposed_carbon.get(
        "total_facility_energy_kwh",
        proposed_carbon.get("facility_energy_kwh", proposed_carbon.get("energy_kwh")),
    )

    base_kg = _validate_finite_number(base_kg_raw, "baseline_carbon_emissions_kg")
    prop_kg = _validate_finite_number(prop_kg_raw, "proposed_carbon_emissions_kg")
    base_energy = _validate_finite_number(
        base_energy_raw, "baseline_facility_energy_kwh"
    )
    prop_energy = _validate_finite_number(
        prop_energy_raw, "proposed_facility_energy_kwh"
    )

    if base_kg < 0.0 or prop_kg < 0.0 or base_energy < 0.0 or prop_energy < 0.0:
        raise CarbonCalculationError(
            "Baseline and proposed energy/carbon values must be non-negative."
        )

    reduction_kg = round(base_kg - prop_kg, 10)
    reduction_g = convert_kg_to_grams(reduction_kg)
    reduction_pct = (
        round((reduction_kg / base_kg) * 100.0, 4) if base_kg > 0.0 else 0.0
    )
    energy_delta_kwh = round(base_energy - prop_energy, 10)

    return {
        "baseline_facility_energy_kwh": round(base_energy, 10),
        "proposed_facility_energy_kwh": round(prop_energy, 10),
        "facility_energy_reduction_kwh": energy_delta_kwh,
        "baseline_carbon_emissions_kg": round(base_kg, 10),
        "proposed_carbon_emissions_kg": round(prop_kg, 10),
        "carbon_reduction_kg": reduction_kg,
        "carbon_reduction_g": reduction_g,
        "carbon_reduction_percent": reduction_pct,
        "is_estimated": True,
        "is_simulated": True,
    }


class CarbonCalculator:
    """Modular, configurable Carbon Emission Calculator supporting regional factors and fleets."""

    def __init__(
        self,
        regional_factors: Optional[Dict[str, RegionalCarbonFactor]] = None,
        default_data_source: str = "simulated",
    ) -> None:
        """Initialize the CarbonCalculator with configurable regional emission factors."""
        self._regions: Dict[str, RegionalCarbonFactor] = dict(
            ILLUSTRATIVE_REGIONAL_FACTORS
        )
        if regional_factors is not None:
            if not isinstance(regional_factors, dict):
                raise CarbonCalculationError(
                    "Invalid regional configuration: 'regional_factors' must be a dict."
                )
            for reg_key, factor in regional_factors.items():
                if not isinstance(factor, RegionalCarbonFactor):
                    raise CarbonCalculationError(
                        f"Invalid regional factor for '{reg_key}': "
                        "expected RegionalCarbonFactor instance."
                    )
                self._regions[reg_key] = factor
        self._default_data_source = default_data_source

    @property
    def regional_factors(self) -> Dict[str, RegionalCarbonFactor]:
        """Return a copy of registered regional carbon intensity factors."""
        return dict(self._regions)

    def register_region(self, factor: RegionalCarbonFactor) -> None:
        """Register or update a regional carbon intensity factor."""
        if not isinstance(factor, RegionalCarbonFactor):
            raise CarbonCalculationError(
                "factor must be an instance of RegionalCarbonFactor."
            )
        self._regions[factor.region] = factor

    def calculate(
        self,
        payload: Optional[Mapping[str, Any]] = None,
        *,
        server_id: Any = None,
        energy_kwh: Any = None,
        carbon_intensity: Any = None,
        region: Any = None,
        energy_scope: Any = None,
        pue: Any = None,
        data_source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Calculate estimated carbon emissions, returning a JSON-compatible dict."""
        effective_source = (
            data_source
            if data_source is not None
            else (
                payload.get("data_source", self._default_data_source)
                if isinstance(payload, Mapping)
                else self._default_data_source
            )
        )
        return calculate_carbon_emissions(
            payload,
            server_id=server_id,
            energy_kwh=energy_kwh,
            carbon_intensity=carbon_intensity,
            region=region,
            energy_scope=energy_scope,
            pue=pue,
            data_source=effective_source,
            custom_regions=self._regions,
        )

    def calculate_fleet(
        self,
        resources: Iterable[Mapping[str, Any]],
        *,
        default_carbon_intensity: Optional[float] = None,
        default_region: str = "example_region",
        default_energy_scope: str = ENERGY_SCOPE_IT_ONLY,
        default_pue: Optional[float] = None,
        default_data_source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Calculate carbon emissions across multiple servers/resources."""
        effective_source = (
            default_data_source
            if default_data_source is not None
            else self._default_data_source
        )
        return calculate_fleet_carbon_emissions(
            resources,
            default_carbon_intensity=default_carbon_intensity,
            default_region=default_region,
            default_energy_scope=default_energy_scope,
            default_pue=default_pue,
            default_data_source=effective_source,
            custom_regions=self._regions,
        )

    def compare_scenarios(
        self,
        baseline_carbon: Mapping[str, Any],
        proposed_carbon: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Compare baseline and proposed carbon emission results."""
        return compare_carbon_scenarios(baseline_carbon, proposed_carbon)

    def calculate_model(
        self,
        payload: Optional[Mapping[str, Any]] = None,
        **kwargs: Any,
    ) -> CarbonCalculationResult:
        """Calculate estimated carbon emissions, returning a Pydantic model."""
        data = self.calculate(payload, **kwargs)
        return CarbonCalculationResult(**data)


if __name__ == "__main__":
    sample_input = {
        "server_id": "server_001",
        "energy_kwh": 0.14,
        "carbon_intensity": 0.7,
        "region": "example_region",
        "energy_scope": "it_only",
        "pue": 1.5,
        "data_source": "simulated",
    }
    sample_output = calculate_carbon_emissions(sample_input)
    print(json.dumps(sample_output, indent=2))
