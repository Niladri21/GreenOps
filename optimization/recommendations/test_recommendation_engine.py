"""Unit tests for the GreenOps Optimization Recommendation Engine (`optimization.recommendations`).

Covers:
    - Underutilized server (with null savings by default, and scenario savings when hardware params supplied)
    - High CPU utilization
    - High RAM (memory) utilization
    - High disk utilization
    - Low network activity (only when supported by historical data)
    - Anomaly detection
    - Predicted capacity pressure (distinguished from current measurements)
    - Missing metrics
    - Invalid values (negative, > 100%, NaN, inf, wrong types)
    - Duplicate recommendation prevention
    - Multiple servers
    - No recommendation when thresholds are not met
"""

import unittest
import uuid

try:
    from .consolidation import summarize_consolidation_candidates
    from .engine import (
        APPROVAL_PENDING,
        PRIORITY_HIGH,
        PRIORITY_LOW,
        PRIORITY_MEDIUM,
        REC_ANOMALY_DETECTED,
        REC_HIGH_CPU_UTILIZATION,
        REC_HIGH_DISK_UTILIZATION,
        REC_HIGH_MEMORY_UTILIZATION,
        REC_LOW_NETWORK_ACTIVITY,
        REC_PREDICTED_CAPACITY_PRESSURE,
        REC_UNDERUTILIZED_SERVER,
        RecommendationEngine,
        RecommendationThresholds,
        RecommendationValidationError,
        generate_recommendations,
    )
except ImportError:
    from consolidation import (  # type: ignore[no-redef]
        summarize_consolidation_candidates,
    )
    from engine import (  # type: ignore[no-redef]
        APPROVAL_PENDING,
        PRIORITY_HIGH,
        PRIORITY_LOW,
        PRIORITY_MEDIUM,
        REC_ANOMALY_DETECTED,
        REC_HIGH_CPU_UTILIZATION,
        REC_HIGH_DISK_UTILIZATION,
        REC_HIGH_MEMORY_UTILIZATION,
        REC_LOW_NETWORK_ACTIVITY,
        REC_PREDICTED_CAPACITY_PRESSURE,
        REC_UNDERUTILIZED_SERVER,
        RecommendationEngine,
        RecommendationThresholds,
        RecommendationValidationError,
        generate_recommendations,
    )


def _base_healthy_server(server_id: str = "server_001") -> dict:
    """Return a baseline server dictionary that does not trigger any rules."""
    return {
        "server_id": server_id,
        "cpu_usage": 45.0,
        "memory_usage": 55.0,
        "disk_usage": 60.0,
        "network_upload_mbps": 25.0,
        "network_download_mbps": 40.0,
        "data_source": "measured",
    }


class TestOptimizationRecommendationEngine(unittest.TestCase):
    """Comprehensive unit tests for the Optimization Recommendation Engine."""

    # ------------------------------------------------------------------
    # 1. Underutilized Server (Rule A) & Energy/Carbon Integration
    # ------------------------------------------------------------------

    def test_underutilized_server_without_hardware_params_returns_null_savings(self) -> None:
        """CPU < 10% triggers UNDERUTILIZED_SERVER with Medium priority and null savings when power specs are absent."""
        payload = _base_healthy_server("srv_under_01")
        payload["cpu_usage"] = 7.5

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]

        # Validate UUID format
        uuid.UUID(rec["recommendation_id"])
        self.assertEqual(rec["server_id"], "srv_under_01")
        self.assertEqual(rec["recommendation_type"], REC_UNDERUTILIZED_SERVER)
        self.assertEqual(rec["priority"], PRIORITY_MEDIUM)
        self.assertEqual(rec["approval_status"], APPROVAL_PENDING)
        self.assertIsNone(rec["estimated_energy_saving_kwh"])
        self.assertIsNone(rec["estimated_carbon_saving_kg"])
        self.assertEqual(rec["evidence"]["current_cpu_usage_percent"], 7.5)

    def test_underutilized_server_with_scenario_power_and_carbon_integration(self) -> None:
        """When baseline and target hardware power specs are provided, scenario savings are computed."""
        payload = _base_healthy_server("srv_under_scenario")
        payload.update(
            {
                "cpu_usage": 5.0,
                "idle_power_watts": 80.0,
                "max_power_watts": 200.0,
                "target_idle_power_watts": 40.0,
                "target_max_power_watts": 100.0,
                "duration_hours": 10.0,
                "carbon_intensity": 0.5,
                "region": "example_region",
                "energy_scope": "it_only",
                "pue": 1.2,
                "data_source": "simulated",
            }
        )
        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]

        self.assertIsNotNone(rec["estimated_energy_saving_kwh"])
        self.assertIsNotNone(rec["estimated_carbon_saving_kg"])
        self.assertGreater(rec["estimated_energy_saving_kwh"], 0.0)
        self.assertGreater(rec["estimated_carbon_saving_kg"], 0.0)
        self.assertTrue(
            rec["evidence"]["scenario_savings_estimate"]["is_scenario_estimate"]
        )

    # ------------------------------------------------------------------
    # 2. High CPU Utilization (Rule B)
    # ------------------------------------------------------------------

    def test_high_cpu_utilization(self) -> None:
        """CPU > 90% triggers HIGH_CPU_UTILIZATION with High priority."""
        payload = _base_healthy_server("srv_high_cpu")
        payload["cpu_usage"] = 94.5

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_HIGH_CPU_UTILIZATION)
        self.assertEqual(rec["priority"], PRIORITY_HIGH)
        self.assertIsNone(rec["estimated_energy_saving_kwh"])
        self.assertIsNone(rec["estimated_carbon_saving_kg"])

    # ------------------------------------------------------------------
    # 3. High RAM / Memory Utilization (Rule C)
    # ------------------------------------------------------------------

    def test_high_ram_utilization(self) -> None:
        """Memory > 85% triggers HIGH_MEMORY_UTILIZATION with High priority."""
        payload = _base_healthy_server("srv_high_mem")
        payload["memory_usage"] = 88.2

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_HIGH_MEMORY_UTILIZATION)
        self.assertEqual(rec["priority"], PRIORITY_HIGH)
        self.assertEqual(rec["evidence"]["current_memory_usage_percent"], 88.2)

    # ------------------------------------------------------------------
    # 4. High Disk Utilization (Rule D)
    # ------------------------------------------------------------------

    def test_high_disk_utilization(self) -> None:
        """Disk > 85% triggers HIGH_DISK_UTILIZATION with Medium priority."""
        payload = _base_healthy_server("srv_high_disk")
        payload["disk_usage"] = 91.0

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_HIGH_DISK_UTILIZATION)
        self.assertEqual(rec["priority"], PRIORITY_MEDIUM)
        self.assertEqual(rec["evidence"]["current_disk_usage_percent"], 91.0)

    # ------------------------------------------------------------------
    # 5. Low Network Activity (Rule E - requires historical support)
    # ------------------------------------------------------------------

    def test_low_network_activity_requires_historical_support(self) -> None:
        """Low network activity without historical data must NOT trigger a recommendation."""
        payload = _base_healthy_server("srv_low_net")
        payload["network_upload_mbps"] = 0.1
        payload["network_download_mbps"] = 0.2

        # Without historical_metrics -> no recommendation
        recs_no_hist = generate_recommendations(payload)
        self.assertEqual(len(recs_no_hist), 0)

        # With sustained historical low network samples -> triggers LOW_NETWORK_ACTIVITY
        payload["historical_metrics"] = [
            {"network_upload_mbps": 0.1, "network_download_mbps": 0.1},
            {"network_upload_mbps": 0.2, "network_download_mbps": 0.1},
            {"network_upload_mbps": 0.05, "network_download_mbps": 0.15},
        ]
        recs_with_hist = generate_recommendations(payload)
        self.assertEqual(len(recs_with_hist), 1)
        rec = recs_with_hist[0]
        self.assertEqual(rec["recommendation_type"], REC_LOW_NETWORK_ACTIVITY)
        self.assertEqual(rec["priority"], PRIORITY_LOW)
        self.assertIn("does not alone prove", rec["evidence"]["caveat"])
        self.assertEqual(
            summarize_consolidation_candidates(recs_with_hist), ["srv_low_net"]
        )

    # ------------------------------------------------------------------
    # 6. Anomaly Detection (Rule F)
    # ------------------------------------------------------------------

    def test_anomaly_detection(self) -> None:
        """ML anomaly detection triggers ANOMALY_DETECTED with metric and anomaly evidence."""
        payload = _base_healthy_server("srv_anomaly")
        payload["anomaly_detection"] = {
            "is_anomaly": True,
            "metric": "memory_usage",
            "score": 0.94,
            "details": "Unexpected memory growth rate compared to weekly pattern.",
        }

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_ANOMALY_DETECTED)
        self.assertEqual(rec["priority"], PRIORITY_HIGH)
        self.assertEqual(rec["evidence"]["metric"], "memory_usage")
        self.assertEqual(rec["evidence"]["anomaly_score"], 0.94)
        self.assertTrue(rec["evidence"]["anomaly_detected"])

    # ------------------------------------------------------------------
    # 7. Predicted Capacity Pressure (Rule G)
    # ------------------------------------------------------------------

    def test_predicted_capacity_pressure(self) -> None:
        """Predicted CPU > 90% triggers PREDICTED_CAPACITY_PRESSURE and distinguishes prediction from measurement."""
        payload = _base_healthy_server("srv_predicted")
        payload["cpu_usage"] = 58.0  # Current measured CPU is normal
        payload["predicted_cpu_utilization"] = 93.5

        recs = generate_recommendations(payload)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["recommendation_type"], REC_PREDICTED_CAPACITY_PRESSURE)
        self.assertEqual(rec["priority"], PRIORITY_HIGH)
        self.assertTrue(rec["evidence"]["is_prediction"])
        self.assertEqual(
            rec["evidence"]["measurement_type"],
            "ml_forecast_not_current_measurement",
        )
        self.assertEqual(rec["evidence"]["current_measured_cpu_usage_percent"], 58.0)
        self.assertEqual(rec["evidence"]["predicted_cpu_utilization_percent"], 93.5)

    # ------------------------------------------------------------------
    # 8. Missing Metrics & Invalid Values
    # ------------------------------------------------------------------

    def test_missing_metrics_rejected(self) -> None:
        """Missing any required metric must raise RecommendationValidationError."""
        required_keys = [
            "server_id",
            "cpu_usage",
            "memory_usage",
            "disk_usage",
            "network_upload_mbps",
            "network_download_mbps",
        ]
        for key in required_keys:
            with self.subTest(missing_key=key):
                payload = _base_healthy_server()
                del payload[key]
                with self.assertRaises(RecommendationValidationError):
                    generate_recommendations(payload)

    def test_invalid_values_rejected(self) -> None:
        """Out-of-range percentages, negative network speeds, NaN, inf, and booleans must fail."""
        invalid_cases = [
            ("cpu_usage", -1.0),
            ("cpu_usage", 105.0),
            ("cpu_usage", float("nan")),
            ("cpu_usage", float("inf")),
            ("cpu_usage", True),
            ("memory_usage", -5.0),
            ("memory_usage", 100.1),
            ("disk_usage", -0.1),
            ("disk_usage", 120.0),
            ("network_upload_mbps", -10.0),
            ("network_download_mbps", -0.5),
            ("predicted_cpu_utilization", 150.0),
            ("server_id", "   "),
            ("server_id", 123),
        ]
        for field_name, bad_value in invalid_cases:
            with self.subTest(field=field_name, value=bad_value):
                payload = _base_healthy_server()
                payload[field_name] = bad_value
                with self.assertRaises(RecommendationValidationError):
                    generate_recommendations(payload)

    # ------------------------------------------------------------------
    # 9. Duplicate Recommendation Prevention & Multiple Servers
    # ------------------------------------------------------------------

    def test_duplicate_recommendation_prevention(self) -> None:
        """Duplicate entries for the same server and condition in a batch must be deduplicated."""
        srv = _base_healthy_server("srv_dup_01")
        srv["cpu_usage"] = 95.0

        # Passing the same server condition twice in the batch
        recs = generate_recommendations([srv, dict(srv)])
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["server_id"], "srv_dup_01")
        self.assertEqual(recs[0]["recommendation_type"], REC_HIGH_CPU_UTILIZATION)

    def test_multiple_servers_evaluation(self) -> None:
        """Engine evaluates multiple servers and returns recommendations per server."""
        srv_a = _base_healthy_server("srv_alpha")
        srv_a["cpu_usage"] = 4.0  # Underutilized

        srv_b = _base_healthy_server("srv_beta")  # Healthy (0 recs)

        srv_c = _base_healthy_server("srv_gamma")
        srv_c["memory_usage"] = 90.0  # High Memory
        srv_c["disk_usage"] = 92.0  # High Disk

        recs = generate_recommendations([srv_a, srv_b, srv_c])
        self.assertEqual(len(recs), 3)

        by_server = [(r["server_id"], r["recommendation_type"]) for r in recs]
        self.assertEqual(
            by_server,
            [
                ("srv_alpha", REC_UNDERUTILIZED_SERVER),
                ("srv_gamma", REC_HIGH_MEMORY_UTILIZATION),
                ("srv_gamma", REC_HIGH_DISK_UTILIZATION),
            ],
        )

    # ------------------------------------------------------------------
    # 10. No Recommendation When Thresholds Are Not Met
    # ------------------------------------------------------------------

    def test_no_recommendation_when_thresholds_not_met(self) -> None:
        """Healthy servers within normal operating bounds must produce an empty list."""
        healthy = _base_healthy_server("srv_healthy")
        # Also test boundary values (10% CPU, 90% CPU, 85% RAM, 85% Disk)
        boundary = {
            "server_id": "srv_boundary",
            "cpu_usage": 10.0,
            "memory_usage": 85.0,
            "disk_usage": 85.0,
            "network_upload_mbps": 5.0,
            "network_download_mbps": 5.0,
            "predicted_cpu_utilization": 90.0,
        }
        recs = generate_recommendations([healthy, boundary])
        self.assertEqual(recs, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

