"""Underutilization detection rules for server CPU metrics."""

from typing import List, Optional, Tuple


def check_underutilized_cpu(
    cpu_usage: float,
    threshold_percent: float = 10.0,
    historical_cpu_samples: Optional[List[float]] = None,
) -> Tuple[bool, float]:
    """Check whether server CPU utilization is consistently below the underutilization threshold.

    If `historical_cpu_samples` are provided (non-empty), both the current
    `cpu_usage` and all historical samples must be strictly below `threshold_percent`
    to confirm consistent underutilization. If no historical samples are provided,
    evaluates the current `cpu_usage` measurement against `threshold_percent`.

    Args:
        cpu_usage: Current CPU utilization percentage (0-100).
        threshold_percent: Underutilization threshold percentage (default 10.0%).
        historical_cpu_samples: Optional list of historical CPU utilization percentages.

    Returns:
        Tuple of `(is_underutilized, observed_average_cpu)`.
    """
    if historical_cpu_samples:
        all_samples = [cpu_usage, *historical_cpu_samples]
        is_consistently_low = all(val < threshold_percent for val in all_samples)
        avg_cpu = round(sum(all_samples) / len(all_samples), 4)
        return is_consistently_low, avg_cpu

    return cpu_usage < threshold_percent, round(cpu_usage, 4)
