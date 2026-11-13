"""Core infrastructure energy consumption estimator.

Separates strict input validation from the mathematical power/energy calculation
logic and produces JSON-compatible, FastAPI-ready structured outputs.

Scientific Limitation:
    CPU utilization is only a proxy for server power consumption. The linear
    model is a simplified estimation approach, not a substitute for physical
    power measurements. Estimated values are explicitly flagged with
    `is_estimated=True` and must never be labeled as actual measured power.
"""

import json
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

try:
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
except ImportError:
    from hardware_profiles import (  # type: ignore[no-redef]
        DEFAULT_HARDWARE_PROFILES,
        HardwarePowerProfile,
        get_hardware_profile,
    )
    from power_models import (  # type: ignore[no-redef]
        CALCULATION_METHOD_LINEAR_CPU,
        calculate_energy_kwh,
        calculate_linear_power_watts,
        cpu_percentage_to_fraction,
    )


class EnergyEstimationError(ValueError):
    """Raised when energy estimation input parameters fail validation."""


class EnergyEstimationInput(BaseModel):
    """Validated input model for server energy estimation (FastAPI-compatible)."""

    model_config = ConfigDict(extra="forbid")

    server_id: str = Field(..., description="Unique identifier of the server.")
    cpu_usage: float = Field(
        ..., description="CPU utilization percentage between 0 and 100."
    )
    idle_power_watts: float = Field(
        ..., description="Idle power consumption in watts (P_idle)."
    )
    max_power_watts: float = Field(
        ..., description="Maximum power consumption in watts (P_max)."
    )
    duration_hours: float = Field(
        ..., description="Measurement duration in hours (> 0)."
    )
    data_source: str = Field(
        default="simulated",
        description="Origin of the input telemetry (e.g., 'simulated', 'telemetry').",
    )


class EnergyEstimationResult(BaseModel):
    """Structured JSON-compatible output of the Energy Estimation Engine."""

    model_config = ConfigDict(extra="forbid")

    server_id: str = Field(..., description="Unique identifier of the server.")
    cpu_usage: float = Field(
        ..., description="CPU utilization percentage between 0 and 100."
    )
    estimated_power_watts: float = Field(
        ..., description="Estimated average power consumption in watts."
    )
    energy_kwh: float = Field(
        ..., description="Estimated electrical energy consumption in kWh."
    )
    duration_hours: Union[int, float] = Field(
        ..., description="Measurement duration in hours."
    )
    calculation_method: str = Field(
        default=CALCULATION_METHOD_LINEAR_CPU,
        description="Identifier of the estimation methodology used.",
    )
    data_source: str = Field(
        default="simulated",
        description="Source of the telemetry input data.",
    )
    is_estimated: bool = Field(
        default=True,
        description=(
            "Always True for model-based estimates; distinguishes estimates "
            "from physical hardware power measurements."
        ),
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return a standard JSON-serializable dictionary representation."""
        return self.model_dump()


class FleetEnergyEstimationResult(BaseModel):
    """Aggregated energy estimation output across multiple servers."""

    model_config = ConfigDict(extra="forbid")

    server_count: int = Field(..., description="Number of servers evaluated.")
    total_estimated_power_watts: float = Field(
        ..., description="Sum of estimated average server power draw in watts."
    )
    average_power_watts: float = Field(
        ..., description="Mean estimated power draw per server in watts."
    )
    total_energy_kwh: float = Field(
        ..., description="Total estimated electrical energy consumption in kWh."
    )
    average_cpu_usage: float = Field(
        ..., description="Average CPU utilization percentage across evaluated servers."
    )
    servers: List[Dict[str, Any]] = Field(
        ..., description="Per-server energy estimation results."
    )
    assumptions: List[str] = Field(
        ..., description="Explicit modeling assumptions applied during estimation."
    )
    calculation_method: str = Field(
        default=CALCULATION_METHOD_LINEAR_CPU,
        description="Identifier of the estimation methodology used.",
    )
    is_estimated: bool = Field(
        default=True,
        description="Always True; distinguishes estimates from physical power meter telemetry.",
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return a standard JSON-serializable dictionary representation."""
        return self.model_dump()


def _validate_finite_number(value: Any, field_name: str) -> float:
    """Validate that a value is a finite int or float (rejecting booleans, None, NaN, inf).

    Args:
        value: Raw input value to validate.
        field_name: Name of the parameter for clear error reporting.

    Returns:
        Validated float value.

    Raises:
        EnergyEstimationError: If the value is missing, non-numeric, boolean, NaN, or infinite.
    """
    if value is None:
        raise EnergyEstimationError(f"Missing required input: '{field_name}'.")

    # In Python, bool is a subclass of int; explicitly reject booleans.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EnergyEstimationError(
            f"Invalid data type for '{field_name}': expected int or float, "
            f"got {type(value).__name__}."
        )

    numeric_value = float(value)
    if math.isnan(numeric_value) or math.isinf(numeric_value):
        raise EnergyEstimationError(
            f"Invalid value for '{field_name}': must be a finite number (not NaN or infinite)."
        )

    return numeric_value


def validate_energy_input(
    *,
    server_id: Any,
    cpu_usage: Any,
    idle_power_watts: Any,
    max_power_watts: Any,
    duration_hours: Any,
    data_source: Any = "simulated",
) -> EnergyEstimationInput:
    """Validate all inputs for the energy estimator before calculation.

    Handles:
        - Missing inputs (None)
        - Invalid data types (strings, booleans, objects)
        - NaN and infinite values
        - CPU utilization below 0 or above 100
        - Negative idle or maximum power
        - Maximum power lower than idle power
        - Zero or negative duration

    Args:
        server_id: Unique server identifier string.
        cpu_usage: CPU utilization percentage (0 to 100).
        idle_power_watts: Idle power in watts (>= 0).
        max_power_watts: Maximum power in watts (>= idle_power_watts).
        duration_hours: Duration in hours (> 0).
        data_source: Source descriptor string (defaults to "simulated").

    Returns:
        A validated EnergyEstimationInput object.

    Raises:
        EnergyEstimationError: If any validation check fails.
    """
    if server_id is None:
        raise EnergyEstimationError("Missing required input: 'server_id'.")
    if not isinstance(server_id, str):
        raise EnergyEstimationError(
            f"Invalid data type for 'server_id': expected str, got {type(server_id).__name__}."
        )
    cleaned_server_id = server_id.strip()
    if not cleaned_server_id:
        raise EnergyEstimationError("Invalid 'server_id': must be a non-empty string.")

    if data_source is None or not isinstance(data_source, str) or not data_source.strip():
        raise EnergyEstimationError("Invalid 'data_source': must be a non-empty string.")

    cpu_val = _validate_finite_number(cpu_usage, "cpu_usage")
    idle_val = _validate_finite_number(idle_power_watts, "idle_power_watts")
    max_val = _validate_finite_number(max_power_watts, "max_power_watts")
    duration_val = _validate_finite_number(duration_hours, "duration_hours")

    if cpu_val < 0.0 or cpu_val > 100.0:
        raise EnergyEstimationError(
            f"Invalid 'cpu_usage' ({cpu_val}): CPU utilization must be between 0 and 100%."
        )

    if idle_val < 0.0:
        raise EnergyEstimationError(
            f"Invalid 'idle_power_watts' ({idle_val}): idle power cannot be negative."
        )

    if max_val < 0.0:
        raise EnergyEstimationError(
            f"Invalid 'max_power_watts' ({max_val}): maximum power cannot be negative."
        )

    if max_val < idle_val:
        raise EnergyEstimationError(
            f"Invalid power configuration: 'max_power_watts' ({max_val}) cannot be lower "
            f"than 'idle_power_watts' ({idle_val})."
        )

    if duration_val <= 0.0:
        raise EnergyEstimationError(
            f"Invalid 'duration_hours' ({duration_val}): duration must be greater than 0."
        )

    return EnergyEstimationInput(
        server_id=cleaned_server_id,
        cpu_usage=cpu_val,
        idle_power_watts=idle_val,
        max_power_watts=max_val,
        duration_hours=duration_val,
        data_source=data_source.strip(),
    )


def _compute_from_validated_input(
    validated: EnergyEstimationInput,
) -> EnergyEstimationResult:
    """Execute deterministic power and energy math on validated inputs.

    Args:
        validated: Validated EnergyEstimationInput instance.

    Returns:
        Structured EnergyEstimationResult.
    """
    u_fraction = cpu_percentage_to_fraction(validated.cpu_usage)
    raw_power_watts = calculate_linear_power_watts(
        idle_power_watts=validated.idle_power_watts,
        max_power_watts=validated.max_power_watts,
        cpu_utilization_fraction=u_fraction,
    )
    raw_energy_kwh = calculate_energy_kwh(
        power_watts=raw_power_watts,
        duration_hours=validated.duration_hours,
    )

    # Round to 10 decimal places to prevent IEEE 754 floating-point representation
    # artifacts (e.g., 134.60000000000002 -> 134.6) while preserving full precision.
    estimated_power_watts = round(raw_power_watts, 10)
    energy_kwh = round(raw_energy_kwh, 10)
    duration_out: Union[int, float] = (
        int(validated.duration_hours)
        if validated.duration_hours.is_integer()
        else round(validated.duration_hours, 10)
    )

    return EnergyEstimationResult(
        server_id=validated.server_id,
        cpu_usage=round(validated.cpu_usage, 10),
        estimated_power_watts=estimated_power_watts,
        energy_kwh=energy_kwh,
        duration_hours=duration_out,
        calculation_method=CALCULATION_METHOD_LINEAR_CPU,
        data_source=validated.data_source,
        is_estimated=True,
    )


def estimate_energy(
    payload: Optional[Mapping[str, Any]] = None,
    *,
    server_id: Any = None,
    cpu_usage: Any = None,
    idle_power_watts: Any = None,
    max_power_watts: Any = None,
    duration_hours: Any = None,
    server_type: Optional[str] = None,
    fallback_server_type: Optional[str] = None,
    data_source: str = "simulated",
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> Dict[str, Any]:
    """Estimate server power (W) and energy consumption (kWh) from a dict or keyword args.

    Supports both direct dictionary payloads (matching the JSON specification) and
    explicit keyword arguments, as well as optional hardware profile lookup via
    `server_type` (or `hardware_profile`) and safe fallback via `fallback_server_type`.

    Args:
        payload: Optional mapping containing input fields:
            `server_id`, `cpu_usage`, `idle_power_watts`, `max_power_watts`,
            `duration_hours`, and optionally `server_type`/`hardware_profile` or `data_source`.
        server_id: Server identifier (if not provided in payload).
        cpu_usage: CPU utilization percentage 0-100 (if not provided in payload).
        idle_power_watts: Idle power in watts (optional if `server_type` is given).
        max_power_watts: Max power in watts (optional if `server_type` is given).
        duration_hours: Measurement duration in hours.
        server_type: Optional hardware profile name to supply default idle/max power.
        fallback_server_type: Optional fallback hardware profile name used only when
            `idle_power_watts`, `max_power_watts`, and `server_type` are all omitted.
        data_source: Source label for input data (defaults to "simulated").
        custom_profiles: Optional dictionary of custom HardwarePowerProfile definitions.

    Returns:
        JSON-serializable dictionary with keys:
            - `server_id`
            - `cpu_usage`
            - `estimated_power_watts`
            - `energy_kwh`
            - `duration_hours`
            - `calculation_method`
            - `data_source`
            - `is_estimated`

    Raises:
        EnergyEstimationError: If inputs are missing, malformed, or out of range.
    """
    if payload is not None:
        if not isinstance(payload, Mapping):
            raise EnergyEstimationError(
                f"Invalid payload type: expected dict or Mapping, got {type(payload).__name__}."
            )
        server_id = payload.get("server_id", server_id)
        cpu_usage = payload.get("cpu_usage", cpu_usage)
        idle_power_watts = payload.get("idle_power_watts", idle_power_watts)
        max_power_watts = payload.get(
            "max_power_watts", payload.get("peak_power_watts", max_power_watts)
        )
        duration_hours = payload.get("duration_hours", duration_hours)
        server_type = payload.get(
            "server_type", payload.get("hardware_profile", server_type)
        )
        data_source = payload.get("data_source", data_source)

    effective_profile_name = server_type or fallback_server_type
    if effective_profile_name is not None and (
        idle_power_watts is None or max_power_watts is None
    ):
        try:
            profile = get_hardware_profile(
                effective_profile_name, custom_profiles=custom_profiles
            )
        except (KeyError, ValueError) as exc:
            raise EnergyEstimationError(str(exc)) from exc

        if idle_power_watts is None:
            idle_power_watts = profile.idle_power_watts
        if max_power_watts is None:
            max_power_watts = profile.max_power_watts

    validated = validate_energy_input(
        server_id=server_id,
        cpu_usage=cpu_usage,
        idle_power_watts=idle_power_watts,
        max_power_watts=max_power_watts,
        duration_hours=duration_hours,
        data_source=data_source,
    )
    result = _compute_from_validated_input(validated)
    return result.to_dict()


def estimate_fleet_energy(
    servers: Iterable[Mapping[str, Any]],
    *,
    default_duration_hours: Optional[float] = None,
    fallback_server_type: Optional[str] = None,
    default_data_source: str = "simulated",
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> Dict[str, Any]:
    """Estimate power and energy consumption across multiple servers.

    Args:
        servers: Non-empty iterable of per-server telemetry dictionaries.
        default_duration_hours: Optional duration (hours) used when a server dict
            omits `duration_hours`.
        fallback_server_type: Optional hardware profile name (e.g., `'standard_rack'`)
            applied safely when a server omits explicit `idle_power_watts`/`max_power_watts`
            and `server_type`.
        default_data_source: Default `data_source` label when omitted per server.
        custom_profiles: Optional dictionary of custom `HardwarePowerProfile` objects.

    Returns:
        JSON-serializable dictionary representing `FleetEnergyEstimationResult`.

    Raises:
        EnergyEstimationError: If `servers` is empty, invalid, or any server fails validation.
    """
    if not isinstance(servers, Iterable) or isinstance(servers, (str, bytes, Mapping)):
        raise EnergyEstimationError(
            "Invalid 'servers': expected a non-empty list or iterable of server dicts."
        )

    server_list = list(servers)
    if not server_list:
        raise EnergyEstimationError("Invalid 'servers': server list cannot be empty.")

    results: List[Dict[str, Any]] = []
    used_fallback = False

    for idx, srv in enumerate(server_list):
        if not isinstance(srv, Mapping):
            raise EnergyEstimationError(
                f"Invalid server entry at index {idx}: expected dict, got {type(srv).__name__}."
            )
        has_explicit_power = (
            srv.get("idle_power_watts") is not None
            and (
                srv.get("max_power_watts") is not None
                or srv.get("peak_power_watts") is not None
            )
        )
        has_profile = (
            srv.get("server_type") is not None
            or srv.get("hardware_profile") is not None
        )
        if not has_explicit_power and not has_profile and fallback_server_type:
            used_fallback = True

        duration = srv.get("duration_hours", default_duration_hours)
        source = srv.get("data_source", default_data_source)
        res = estimate_energy(
            srv,
            duration_hours=duration,
            fallback_server_type=fallback_server_type,
            data_source=source,
            custom_profiles=custom_profiles,
        )
        results.append(res)

    count = len(results)
    total_power = round(sum(r["estimated_power_watts"] for r in results), 10)
    avg_power = round(total_power / count, 10)
    total_energy = round(sum(r["energy_kwh"] for r in results), 10)
    avg_cpu = round(sum(r["cpu_usage"] for r in results) / count, 10)

    assumptions = [
        "CPU utilization is used as a linear proxy for server power consumption: P = P_idle + (P_max - P_idle) * U.",
        "Energy is calculated as E (kWh) = P (W) * Duration (hours) / 1000.",
        "All outputs are model-based estimates (is_estimated=True), not physical power-meter measurements.",
    ]
    if used_fallback and fallback_server_type:
        assumptions.append(
            f"Missing hardware power specifications defaulted to configurable profile '{fallback_server_type}'."
        )

    fleet_result = FleetEnergyEstimationResult(
        server_count=count,
        total_estimated_power_watts=total_power,
        average_power_watts=avg_power,
        total_energy_kwh=total_energy,
        average_cpu_usage=avg_cpu,
        servers=results,
        assumptions=assumptions,
        calculation_method=CALCULATION_METHOD_LINEAR_CPU,
        is_estimated=True,
    )
    return fleet_result.to_dict()


class EnergyEstimator:
    """Modular, configurable server energy estimator supporting multiple server types and fleets."""

    def __init__(
        self,
        profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
        default_data_source: str = "simulated",
        fallback_server_type: Optional[str] = None,
    ) -> None:
        """Initialize the EnergyEstimator with configurable server hardware profiles.

        Args:
            profiles: Optional custom dictionary of server type profiles. Merged with
                `DEFAULT_HARDWARE_PROFILES`.
            default_data_source: Default `data_source` tag for estimations.
            fallback_server_type: Optional profile name used when a server payload omits
                both explicit power watts and `server_type`.
        """
        self._profiles: Dict[str, HardwarePowerProfile] = dict(DEFAULT_HARDWARE_PROFILES)
        if profiles:
            self._profiles.update(profiles)
        self._default_data_source = default_data_source
        self._fallback_server_type = fallback_server_type

    @property
    def profiles(self) -> Dict[str, HardwarePowerProfile]:
        """Return a copy of registered hardware power profiles."""
        return dict(self._profiles)

    def register_profile(self, profile: HardwarePowerProfile) -> None:
        """Register or update a server hardware power profile."""
        if not isinstance(profile, HardwarePowerProfile):
            raise TypeError("profile must be an instance of HardwarePowerProfile.")
        self._profiles[profile.profile_name] = profile

    def estimate(
        self,
        payload: Optional[Mapping[str, Any]] = None,
        *,
        server_id: Any = None,
        cpu_usage: Any = None,
        idle_power_watts: Any = None,
        max_power_watts: Any = None,
        duration_hours: Any = None,
        server_type: Optional[str] = None,
        fallback_server_type: Optional[str] = None,
        data_source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Estimate server power and energy consumption, returning a JSON-ready dict."""
        effective_source = (
            data_source if data_source is not None else self._default_data_source
        )
        effective_fallback = (
            fallback_server_type
            if fallback_server_type is not None
            else self._fallback_server_type
        )
        return estimate_energy(
            payload,
            server_id=server_id,
            cpu_usage=cpu_usage,
            idle_power_watts=idle_power_watts,
            max_power_watts=max_power_watts,
            duration_hours=duration_hours,
            server_type=server_type,
            fallback_server_type=effective_fallback,
            data_source=effective_source,
            custom_profiles=self._profiles,
        )

    def estimate_fleet(
        self,
        servers: Iterable[Mapping[str, Any]],
        *,
        default_duration_hours: Optional[float] = None,
        fallback_server_type: Optional[str] = None,
        default_data_source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Estimate energy consumption for a fleet of multiple servers."""
        effective_source = (
            default_data_source
            if default_data_source is not None
            else self._default_data_source
        )
        effective_fallback = (
            fallback_server_type
            if fallback_server_type is not None
            else self._fallback_server_type
        )
        return estimate_fleet_energy(
            servers,
            default_duration_hours=default_duration_hours,
            fallback_server_type=effective_fallback,
            default_data_source=effective_source,
            custom_profiles=self._profiles,
        )

    def estimate_model(
        self,
        payload: Optional[Mapping[str, Any]] = None,
        **kwargs: Any,
    ) -> EnergyEstimationResult:
        """Estimate server power and energy consumption, returning a Pydantic model."""
        data = self.estimate(payload, **kwargs)
        return EnergyEstimationResult(**data)


if __name__ == "__main__":
    sample_input = {
        "server_id": "server_001",
        "cpu_usage": 45.5,
        "idle_power_watts": 80,
        "max_power_watts": 200,
        "duration_hours": 1,
    }
    sample_output = estimate_energy(sample_input)
    print(json.dumps(sample_output, indent=2))
