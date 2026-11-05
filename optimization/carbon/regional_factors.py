"""Configurable regional grid carbon intensity factors and metadata registry.

Scientific & Accounting Note:
    Regional grid carbon intensity varies by geography, grid mix, time of day,
    and accounting methodology (location-based vs. market-based, average vs.
    marginal). Any built-in entries in this module are explicitly marked as
    illustrative/configurable placeholders and must NOT be treated as verified
    real-world emission factors unless configured with traceable utility/grid
    authority data.
"""

from dataclasses import dataclass
import math
from typing import Dict, Optional


@dataclass(frozen=True)
class RegionalCarbonFactor:
    """Represents a traceable grid carbon intensity configuration for a region.

    Attributes:
        region: Unique identifier for the region or grid zone.
        carbon_intensity: Grid carbon intensity in kg CO2e per kWh (>= 0).
        source: Traceable source description (e.g., 'user_configured', 'illustrative_config').
        effective_period: Time window or reporting year for the factor (e.g., '2026', 'illustrative').
        is_illustrative: True if the value is a placeholder/simulation value rather than
            a verified official grid factor.
    """

    region: str
    carbon_intensity: float
    source: str = "user_configured"
    effective_period: str = "unspecified"
    is_illustrative: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.region, str) or not self.region.strip():
            raise ValueError("region must be a non-empty string.")
        if isinstance(self.carbon_intensity, bool) or not isinstance(
            self.carbon_intensity, (int, float)
        ):
            raise TypeError("carbon_intensity must be a numeric value (int or float).")
        val = float(self.carbon_intensity)
        if math.isnan(val) or math.isinf(val):
            raise ValueError("carbon_intensity must be a finite number.")
        if val < 0.0:
            raise ValueError(
                f"carbon_intensity cannot be negative, got {self.carbon_intensity}."
            )
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("source must be a non-empty string.")
        if not isinstance(self.effective_period, str) or not self.effective_period.strip():
            raise ValueError("effective_period must be a non-empty string.")


# Illustrative, non-verified regional configurations for simulation and testing only.
# Do NOT treat these as verified real-world grid emission factors.
ILLUSTRATIVE_REGIONAL_FACTORS: Dict[str, RegionalCarbonFactor] = {
    "example_region": RegionalCarbonFactor(
        region="example_region",
        carbon_intensity=0.7,
        source="illustrative_specification_example",
        effective_period="illustrative",
        is_illustrative=True,
    ),
    "low_carbon_grid_example": RegionalCarbonFactor(
        region="low_carbon_grid_example",
        carbon_intensity=0.08,
        source="illustrative_simulation_profile",
        effective_period="illustrative",
        is_illustrative=True,
    ),
    "medium_carbon_grid_example": RegionalCarbonFactor(
        region="medium_carbon_grid_example",
        carbon_intensity=0.40,
        source="illustrative_simulation_profile",
        effective_period="illustrative",
        is_illustrative=True,
    ),
    "high_carbon_grid_example": RegionalCarbonFactor(
        region="high_carbon_grid_example",
        carbon_intensity=0.80,
        source="illustrative_simulation_profile",
        effective_period="illustrative",
        is_illustrative=True,
    ),
}


def get_regional_carbon_factor(
    region: str,
    custom_regions: Optional[Dict[str, RegionalCarbonFactor]] = None,
) -> RegionalCarbonFactor:
    """Look up a regional carbon intensity configuration by region identifier.

    Args:
        region: Region identifier string.
        custom_regions: Optional dictionary of user-configured regional factors
            checked prior to the illustrative defaults.

    Returns:
        The matching `RegionalCarbonFactor`.

    Raises:
        ValueError: If `region` is not a non-empty string.
        KeyError: If `region` is not found in `custom_regions` or `ILLUSTRATIVE_REGIONAL_FACTORS`.
    """
    if not isinstance(region, str) or not region.strip():
        raise ValueError("region must be a non-empty string.")

    cleaned_region = region.strip()
    if custom_regions is not None:
        if not isinstance(custom_regions, dict):
            raise ValueError("custom_regions must be a dictionary of RegionalCarbonFactor objects.")
        if cleaned_region in custom_regions:
            factor = custom_regions[cleaned_region]
            if not isinstance(factor, RegionalCarbonFactor):
                raise ValueError(
                    f"Invalid regional configuration for '{cleaned_region}': "
                    "expected RegionalCarbonFactor instance."
                )
            return factor

    if cleaned_region in ILLUSTRATIVE_REGIONAL_FACTORS:
        return ILLUSTRATIVE_REGIONAL_FACTORS[cleaned_region]

    available = sorted(
        set(ILLUSTRATIVE_REGIONAL_FACTORS.keys())
        | (set(custom_regions.keys()) if isinstance(custom_regions, dict) else set())
    )
    raise KeyError(
        f"Unconfigured region '{cleaned_region}' and no explicit 'carbon_intensity' provided. "
        f"Configured regions: {available}"
    )
