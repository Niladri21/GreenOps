"""Hardware power profiles and configurable server specifications.

Provides structured hardware profiles (idle and maximum power in watts) for
different server archetypes, supporting configurable power assumptions without
hardcoding single-server defaults into the calculation logic.
"""

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class HardwarePowerProfile:
    """Represents the baseline power characteristics of a server type.

    Attributes:
        profile_name: Identifier for the server hardware profile.
        idle_power_watts: Power consumption (W) when CPU utilization is 0%.
        max_power_watts: Power consumption (W) when CPU utilization is 100%.
        description: Optional human-readable description of the server class.
    """

    profile_name: str
    idle_power_watts: float
    
    max_power_watts: float
    description: str = ""

    def __post_init__(self) -> None:
        if self.idle_power_watts < 0:
            raise ValueError(
                f"idle_power_watts must be non-negative, got {self.idle_power_watts}."
            )
        if self.max_power_watts < 0:
            raise ValueError(
                f"max_power_watts must be non-negative, got {self.max_power_watts}."
            )
        if self.max_power_watts < self.idle_power_watts:
            raise ValueError(
                f"max_power_watts ({self.max_power_watts}) cannot be lower than "
                f"idle_power_watts ({self.idle_power_watts})."
            )


DEFAULT_HARDWARE_PROFILES: Dict[str, HardwarePowerProfile] = {
    "edge_micro": HardwarePowerProfile(
        profile_name="edge_micro",
        idle_power_watts=25.0,
        max_power_watts=65.0,
        description="Low-power micro/edge server profile",
    ),
    "standard_rack": HardwarePowerProfile(
        profile_name="standard_rack",
        idle_power_watts=80.0,
        max_power_watts=200.0,
        description="Standard 1U/2U general-purpose rack server",
    ),
    "compute_intensive": HardwarePowerProfile(
        profile_name="compute_intensive",
        idle_power_watts=120.0,
        max_power_watts=350.0,
        description="High-core-count compute server",
    ),
    "enterprise_high_density": HardwarePowerProfile(
        profile_name="enterprise_high_density",
        idle_power_watts=200.0,
        max_power_watts=600.0,
        description="High-density multi-socket enterprise server",
    ),
}


def get_hardware_profile(
    profile_name: str,
    custom_profiles: Optional[Dict[str, HardwarePowerProfile]] = None,
) -> HardwarePowerProfile:
    """Retrieve a hardware power profile by name.

    Args:
        profile_name: Name of the hardware profile to look up.
        custom_profiles: Optional dictionary of user-supplied profiles to check first.

    Returns:
        The matching HardwarePowerProfile instance.

    Raises:
        KeyError: If the profile name is not found in custom or default profiles.
    """
    if not isinstance(profile_name, str) or not profile_name.strip():
        raise ValueError("profile_name must be a non-empty string.")

    if custom_profiles and profile_name in custom_profiles:
        return custom_profiles[profile_name]

    if profile_name in DEFAULT_HARDWARE_PROFILES:
        return DEFAULT_HARDWARE_PROFILES[profile_name]

    available = sorted(
        set(DEFAULT_HARDWARE_PROFILES.keys())
        | (set(custom_profiles.keys()) if custom_profiles else set())
    )
    raise KeyError(
        f"Unknown hardware profile '{profile_name}'. Available profiles: {available}"
    )
