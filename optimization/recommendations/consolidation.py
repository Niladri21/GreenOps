"""Workload consolidation candidate analysis helpers."""

from typing import Any, Dict, List


def summarize_consolidation_candidates(
    recommendations: List[Dict[str, Any]],
) -> List[str]:
    """Return unique server IDs flagged for underutilization or low network activity.

    Args:
        recommendations: List of generated recommendation dictionaries.

    Returns:
        Sorted list of unique `server_id` strings that may be reviewed by an
        operator for potential workload consolidation.
    """
    candidate_types = {"UNDERUTILIZED_SERVER", "LOW_NETWORK_ACTIVITY"}
    servers = {
        rec["server_id"]
        for rec in recommendations
        if isinstance(rec, dict)
        and rec.get("recommendation_type") in candidate_types
        and isinstance(rec.get("server_id"), str)
    }
    return sorted(servers)
