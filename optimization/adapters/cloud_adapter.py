"""Cloud infrastructure telemetry adapter for GreenOps Optimization (`optimization.adapters.cloud_adapter`).

Normalizes cloud instance telemetry payloads (from Backend/Monitoring) and optional
ML forecast/anomaly payloads into the internal dictionary contract expected by
`optimization.energy`, `optimization.carbon`, `optimization.recommendations`,
and `optimization.scenarios`.
"""

from typing import Any, Dict, Mapping, Optional


def normalize_cloud_telemetry(
    raw_telemetry: Mapping[str, Any],
    *,
    ml_insights: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalize a cloud instance telemetry record into the Optimization module contract.

    Args:
        raw_telemetry: Dictionary containing cloud instance utilization metrics.
        ml_insights: Optional dictionary of ML predictions/anomalies for this instance.

    Returns:
        Normalized server dictionary compatible with `generate_recommendations`,
        `estimate_energy`, and `simulate_scenario`.
    """
    if not isinstance(raw_telemetry, Mapping):
        raise ValueError("raw_telemetry must be a mapping/dictionary.")

    server_id = str(
        raw_telemetry.get(
            "server_id",
            raw_telemetry.get("instance_id", raw_telemetry.get("resource_id", "")),
        )
    ).strip()

    normalized: Dict[str, Any] = {
        "server_id": server_id,
        "cpu_usage": raw_telemetry.get(
            "cpu_usage", raw_telemetry.get("cpu_utilization", raw_telemetry.get("cpu_percent"))
        ),
        "memory_usage": raw_telemetry.get(
            "memory_usage",
            raw_telemetry.get("ram_usage", raw_telemetry.get("memory_percent", 0.0)),
        ),
        "disk_usage": raw_telemetry.get(
            "disk_usage", raw_telemetry.get("disk_percent", 0.0)
        ),
        "network_upload_mbps": raw_telemetry.get(
            "network_upload_mbps", raw_telemetry.get("net_out_mbps", 0.0)
        ),
        "network_download_mbps": raw_telemetry.get(
            "network_download_mbps", raw_telemetry.get("net_in_mbps", 0.0)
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
        if ml_insights.get("predicted_cpu_utilization") is not None:
            normalized["predicted_cpu_utilization"] = ml_insights[
                "predicted_cpu_utilization"
            ]
        if ml_insights.get("predicted_memory_utilization") is not None:
            normalized["predicted_memory_utilization"] = ml_insights[
                "predicted_memory_utilization"
            ]
        if ml_insights.get("anomaly_detection") is not None:
            normalized["anomaly_detection"] = ml_insights["anomaly_detection"]
        if ml_insights.get("workload_classification") is not None:
            normalized["workload_classification"] = ml_insights[
                "workload_classification"
            ]

    return normalized
