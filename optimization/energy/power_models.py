"""Linear CPU utilization power and electrical energy models.

Implements the pure mathematical formulas for estimating server power (watts)
and electrical energy consumption (kWh) from CPU utilization.

Scientific Note:
    CPU utilization is only a proxy for server power consumption. The linear
    model implemented here is a simplified estimation approach, not a substitute
    for physical hardware power measurements (e.g., RAPL, smart PDUs, BMC/IPMI).
"""

CALCULATION_METHOD_LINEAR_CPU: str = "linear_cpu_power_estimation"


def cpu_percentage_to_fraction(cpu_usage_percent: float) -> float:
    """Convert CPU utilization from percentage (0-100) to fraction (0.0-1.0).

    Args:
        cpu_usage_percent: CPU utilization in percentage [0.0, 100.0].

    Returns:
        CPU utilization expressed as a fraction in [0.0, 1.0].
    """
    return float(cpu_usage_percent) / 100.0


def calculate_linear_power_watts(
    idle_power_watts: float,
    max_power_watts: float,
    cpu_utilization_fraction: float,
) -> float:
    """Calculate estimated average server power consumption using the linear CPU model.

    Formula:
        P = P_idle + (P_max - P_idle) * U

    Where:
        - P_idle: Idle power consumption in watts.
        - P_max: Maximum power consumption in watts.
        - U: CPU utilization expressed as a fraction between 0 and 1.

    Args:
        idle_power_watts: Server idle power in watts (P_idle).
        max_power_watts: Server maximum power in watts (P_max).
        cpu_utilization_fraction: CPU utilization fraction in [0.0, 1.0] (U).

    Returns:
        Estimated average power consumption in watts (P).
    """
    return float(
        idle_power_watts
        + (max_power_watts - idle_power_watts) * cpu_utilization_fraction
    )


def calculate_energy_kwh(power_watts: float, duration_hours: float) -> float:
    """Calculate electrical energy consumption in kilowatt-hours (kWh).

    Formula:
        E = (P * Duration in hours) / 1000

    Args:
        power_watts: Estimated average power in watts (P).
        duration_hours: Measurement duration in hours.

    Returns:
        Estimated electrical energy consumption in kilowatt-hours (kWh).
    """
    return float((power_watts * duration_hours) / 1000.0)
