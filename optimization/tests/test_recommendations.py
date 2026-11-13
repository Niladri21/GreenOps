"""Unit tests for the GreenOps Optimization Recommendation Engine inside `optimization/tests/`.

Covers:
    - Underutilized server
    - CPU pressure
    - Memory pressure
    - Disk pressure
    - Anomaly input
    - Predicted capacity pressure (CPU & memory)
    - Missing ML output (telemetry-only graceful operation)
    - Invalid telemetry rejection
    - Adapters normalization
"""

from pathlib import Path
import sys
import unittest

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.adapters import normalize_cloud_telemetry, normalize_onprem_telemetry
from optimization.recommendations import (
    REC_ANOMALY_DETECTED,
    REC_HIGH_CPU_UTILIZATION,
    REC_HIGH_DISK_UTILIZATION,
    REC_HIGH_MEMORY_UTILIZATION,
    REC_PREDICTED_CAPACITY_PRESSURE,
    REC_PREDICTED_MEMORY_PRESSURE,
    REC_UNDERUTILIZED_SERVER,
    RecommendationValidationError,
    generate_recommendations,
)


class TestRecommendationsSuite(unittest.TestCase):
    """Comprehensive tests for `optimization.recommendations` and telemetry adapters."""

    def test_underutilized_server_and_missing_ml_outputs(self) -> None:
        """Verify telemetry-only evaluation works when ML outputs are absent."""
        raw_onprem = {
            "hostname": "node_under_01",
            "cpu_percent": 5.5,
            "ram_percent": 28.0,
            "disk_percent": 40.0,
            "upload_mbps": 10.0,
            "download_mbps": 15.0,
        }
        normalized = normalize_onprem_telemetry(raw_onprem)
        recs = generate_recommendations(normalized)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_UNDERUTILIZED_SERVER)
        self.assertEqual(rec["category"], "infrastructure_optimization")
        self.assertIsNotNone(rec["reason"])
        self.assertIsNotNone(rec["expected_impact"])
        self.assertIsNone(rec["estimated_energy_saving_kwh"])

    def test_cpu_memory_and_disk_pressure(self) -> None:
        """Verify high CPU, high memory, and high disk pressure recommendations."""
        server = {
            "server_id": "srv_saturated",
            "cpu_usage": 95.0,
            "memory_usage": 91.0,
            "disk_usage": 89.0,
            "network_upload_mbps": 50.0,
            "network_download_mbps": 80.0,
        }
        recs = generate_recommendations(server)
        types = {r["recommendation_type"] for r in recs}
        self.assertEqual(
            types,
            {
                REC_HIGH_CPU_UTILIZATION,
                REC_HIGH_MEMORY_UTILIZATION,
                REC_HIGH_DISK_UTILIZATION,
            },
        )

    def test_ml_anomaly_and_predicted_capacity_pressure(self) -> None:
        """Verify ML anomaly and predicted CPU/memory pressure recommendations."""
        raw_cloud = {
            "instance_id": "i-0123456789abcdef0",
            "cpu_utilization": 50.0,
            "memory_usage": 60.0,
            "disk_usage": 50.0,
            "net_out_mbps": 20.0,
            "net_in_mbps": 40.0,
        }
        ml_insights = {
            "predicted_cpu_utilization": 94.0,
            "predicted_memory_utilization": 89.0,
            "anomaly_detection": {
                "is_anomaly": True,
                "metric": "network_in",
                "score": 0.91,
                "details": "Unusual ingress traffic burst.",
            },
        }
        normalized = normalize_cloud_telemetry(raw_cloud, ml_insights=ml_insights)
        recs = generate_recommendations(normalized)
        types = {r["recommendation_type"] for r in recs}
        self.assertEqual(
            types,
            {
                REC_ANOMALY_DETECTED,
                REC_PREDICTED_CAPACITY_PRESSURE,
                REC_PREDICTED_MEMORY_PRESSURE,
            },
        )

    def test_invalid_telemetry_rejected(self) -> None:
        """Verify missing or out-of-range telemetry raises RecommendationValidationError."""
        with self.assertRaises(RecommendationValidationError):
            generate_recommendations({"server_id": "srv_incomplete", "cpu_usage": 50.0})

        with self.assertRaises(RecommendationValidationError):
            generate_recommendations(
                {
                    "server_id": "srv_bad",
                    "cpu_usage": -12.0,
                    "memory_usage": 50.0,
                    "disk_usage": 50.0,
                    "network_upload_mbps": 10.0,
                    "network_download_mbps": 10.0,
                }
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)

