"""Sustained low network activity detection for workload scheduling investigation."""

from typing import Any, Dict, List, Optional, Tuple


def evaluate_sustained_low_network_activity(
    current_upload_mbps: float,
    current_download_mbps: float,
    historical_metrics: Optional[List[Dict[str, Any]]],
    threshold_mbps: float = 1.0,
    min_historical_samples: int = 3,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Detect sustained low network activity ONLY when historical data supports the conclusion.

    Important Engineering Rule:
        - Never trigger a low-network recommendation from a single point-in-time
          reading alone; `historical_metrics` must contain at least
          `min_historical_samples` valid network observations.
        - Do not assume that low network activity alone proves a server is unnecessary
          (e.g., compute-bound batch jobs or standby failover nodes may have low
          network I/O).

    Args:
        current_upload_mbps: Current network upload throughput in Mbps.
        current_download_mbps: Current network download throughput in Mbps.
        historical_metrics: Optional list of historical metric dicts containing
            `network_upload_mbps` and `network_download_mbps`.
        threshold_mbps: Maximum combined (upload + download) Mbps considered low.
        min_historical_samples: Minimum number of historical data points required.

    Returns:
        Tuple of `(is_sustained_low_network, evidence_dict)`.
    """
    if not historical_metrics or len(historical_metrics) < min_historical_samples:
        return False, None

    current_total = current_upload_mbps + current_download_mbps
    if current_total >= threshold_mbps:
        return False, None

    historical_totals: List[float] = []
    for sample in historical_metrics:
        if not isinstance(sample, dict):
            return False, None
        up = sample.get("network_upload_mbps")
        down = sample.get("network_download_mbps")
        if up is None or down is None:
            return False, None
        total = float(up) + float(down)
        if total >= threshold_mbps:
            return False, None
        historical_totals.append(total)

    all_totals = [current_total, *historical_totals]
    avg_total_mbps = round(sum(all_totals) / len(all_totals), 4)
    max_total_mbps = round(max(all_totals), 4)

    evidence = {
        "current_upload_mbps": round(current_upload_mbps, 4),
        "current_download_mbps": round(current_download_mbps, 4),
        "current_combined_mbps": round(current_total, 4),
        "historical_sample_count": len(historical_totals),
        "average_combined_mbps": avg_total_mbps,
        "max_combined_mbps": max_total_mbps,
        "threshold_mbps": threshold_mbps,
        "caveat": (
            "Sustained low network traffic does not alone prove a server is "
            "unnecessary; verify offline batch processing or failover roles before "
            "scheduling or consolidating."
        ),
    }
    return True, evidence
