"""On-premises infrastructure telemetry adapter for GreenOps Optimization (`optimization.adapters.onprem_adapter`).

Normalizes on-premises physical server telemetry (from `monitoring/` psutil collectors
via the Backend) and optional ML outputs into the Optimization module contract.
"""

from typing import Any, Dict, Mapping, Optional


def normalize_onprem_telemetry(
    raw_telemetry: Mapping[str, Any],
    *,
    ml_insights: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalize an on-premises server telemetry record into the Optimization contract.

    Args:
        raw_telemetry: Dictionary containing on-prem server metrics.
        ml_insights: Optional dictionary of ML predictions/anomalies.

    Returns:
        Normalized server dictionary ready for energy, carbon, recommendation,
        and scenario simulation engines.
    """
    if not isinstance(raw_telemetry, Mapping):
        raise ValueError("raw_telemetry must be a mapping/dictionary.")

    server_id = str(
        raw_telemetry.get(
            "server_id",
            raw_telemetry.get("hostname", raw_telemetry.get("node_id", "")),
        )
    ).strip()

    normalized: Dict[str, Any] = {
        "server_id": server_id,
        "cpu_usage": raw_telemetry.get(
            "cpu_usage", raw_telemetry.get("cpu_percent")
        ),
        "memory_usage": raw_telemetry.get(
            "memory_usage",
            raw_telemetry.get("ram_usage", raw_telemetry.get("ram_percent", 0.0)),
        ),
        "disk_usage": raw_telemetry.get(
            "disk_usage", raw_telemetry.get("disk_percent", 0.0)
        ),
        "network_upload_mbps": raw_telemetry.get(
            "network_upload_mbps", raw_telemetry.get("upload_mbps", 0.0)
        ),
        "network_download_mbps": raw_telemetry.get(
            "network_download_mbps", raw_telemetry.get("download_mbps", 0.0)
        ),
        "data_source": raw_telemetry.get("data_source", "measured"),
    }

    for optional_key in (
        "idle_power_watts",
        "max_power_watts",
        "server_type",
        "hardware_profile",
        "duration_hours",
        "region",
        "carbon_intensity",
        "pue",
        "energy_scope",
        "historical_metrics",
    ):
        if raw_telemetry.get(optional_key) is not None:
            normalized[optional_key] = raw_telemetry[optional_key]

    if ml_insights and isinstance(ml_insights, Mapping):
        for ml_key in (
            "predicted_cpu_utilization",
            "predicted_memory_utilization",
            "anomaly_detection",
            "workload_classification",
        ):
            if ml_insights.get(ml_key) is not None:
                normalized[ml_key] = ml_insights[ml_key]

    return normalized
