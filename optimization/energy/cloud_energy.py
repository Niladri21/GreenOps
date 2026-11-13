"""Cloud instance energy and facility PUE estimation utilities.

Provides optional helpers for applying data-center Power Usage Effectiveness (PUE)
when facility overhead is not already included in the server energy estimate.
"""

import math
from typing import Union

Number = Union[int, float]


def apply_pue_overhead(it_energy_kwh: Number, pue: Number = 1.0) -> float:
    """Calculate total facility energy consumption given IT energy and PUE.

    Formula:
        Facility Energy (kWh) = IT Energy (kWh) * PUE

    Args:
        it_energy_kwh: Estimated IT equipment energy in kWh (must be >= 0).
        pue: Power Usage Effectiveness ratio (must be >= 1.0).

    Returns:
        PUE-adjusted facility energy consumption in kWh.

    Raises:
        TypeError: If inputs are not numeric (or are booleans).
        ValueError: If inputs are NaN, infinite, negative, or if pue < 1.0.
    """
    if isinstance(it_energy_kwh, bool) or not isinstance(it_energy_kwh, (int, float)):
        raise TypeError("it_energy_kwh must be a numeric value (int or float).")
    if isinstance(pue, bool) or not isinstance(pue, (int, float)):
        raise TypeError("pue must be a numeric value (int or float).")

    it_val = float(it_energy_kwh)
    pue_val = float(pue)

    if math.isnan(it_val) or math.isinf(it_val):
        raise ValueError("it_energy_kwh must be a finite number (not NaN or infinity).")
    if math.isnan(pue_val) or math.isinf(pue_val):
        raise ValueError("pue must be a finite number (not NaN or infinity).")

    if it_val < 0.0:
        raise ValueError(f"it_energy_kwh must be non-negative, got {it_val}.")
    if pue_val < 1.0:
        raise ValueError(f"pue must be >= 1.0, got {pue_val}.")

    return round(it_val * pue_val, 10)
