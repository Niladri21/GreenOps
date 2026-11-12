"""Unit tests for the GreenOps Energy Estimation Engine inside `optimization/tests/`.

Covers:
    - Normal CPU utilization
    - Zero utilization (0%)
    - High utilization (100%)
    - Missing hardware profile & safe fallback handling
    - Invalid input rejection
    - Multiple servers (fleet estimation)
    - Different time durations
"""

from pathlib import Path
import sys
import unittest

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.energy import (
    EnergyEstimationError,
    EnergyEstimator,
    estimate_energy,
    estimate_fleet_energy,
)


class TestEnergyEngineSuite(unittest.TestCase):
    """Comprehensive tests for `optimization.energy`."""

    def test_normal_zero_and_high_cpu_utilization(self) -> None:
        """Verify exact calculations at 0%, 45.5%, and 100% CPU utilization."""
        zero_res = estimate_energy(
            server_id="srv_zero",
            cpu_usage=0.0,
            idle_power_watts=80.0,
            max_power_watts=200.0,
            duration_hours=1.0,
        )
        self.assertEqual(zero_res["estimated_power_watts"], 80.0)
        self.assertEqual(zero_res["energy_kwh"], 0.08)
        self.assertTrue(zero_res["is_estimated"])

        normal_res = estimate_energy(
            server_id="srv_normal",
            cpu_usage=45.5,
            idle_power_watts=80.0,
            max_power_watts=200.0,
            duration_hours=1.0,
        )
        self.assertEqual(normal_res["estimated_power_watts"], 134.6)
        self.assertEqual(normal_res["energy_kwh"], 0.1346)

        high_res = estimate_energy(
            server_id="srv_high",
            cpu_usage=100.0,
            idle_power_watts=80.0,
            max_power_watts=200.0,
            duration_hours=1.0,
        )
        self.assertEqual(high_res["estimated_power_watts"], 200.0)
        self.assertEqual(high_res["energy_kwh"], 0.2)

    def test_missing_hardware_profile_and_safe_fallback(self) -> None:
        """Verify missing hardware info raises error unless fallback_server_type is configured."""
        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="srv_missing_hw",
                cpu_usage=50.0,
                duration_hours=1.0,
            )

        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="srv_bad_profile",
                cpu_usage=50.0,
                duration_hours=1.0,
                server_type="unknown_profile_xyz",
            )

        # Safe fallback using fallback_server_type="standard_rack" (80W idle, 200W max)
        fallback_res = estimate_energy(
            server_id="srv_fallback",
            cpu_usage=50.0,
            duration_hours=2.0,
            fallback_server_type="standard_rack",
        )
        self.assertEqual(fallback_res["estimated_power_watts"], 140.0)
        self.assertEqual(fallback_res["energy_kwh"], 0.28)

    def test_multiple_servers_and_different_durations(self) -> None:
        """Verify fleet energy estimation across multiple servers and varied time durations."""
        servers = [
            {
                "server_id": "srv_1",
                "cpu_usage": 25.0,
                "server_type": "standard_rack",
                "duration_hours": 2.0,
            },  # P = 110W, E = 0.22 kWh
            {
                "server_id": "srv_2",
                "cpu_usage": 50.0,
                "server_type": "compute_intensive",
                "duration_hours": 4.0,
            },  # P = 235W, E = 0.94 kWh
            {
                "server_id": "srv_3",
                "cpu_usage": 50.0,
                "duration_hours": 1.0,
            },  # Uses fallback_server_type="edge_micro" (25W-65W) -> P = 45W, E = 0.045 kWh
        ]
        fleet = estimate_fleet_energy(
            servers,
            fallback_server_type="edge_micro",
        )
        self.assertEqual(fleet["server_count"], 3)
        self.assertAlmostEqual(fleet["total_estimated_power_watts"], 390.0, places=8)
        self.assertAlmostEqual(fleet["average_power_watts"], 130.0, places=8)
        self.assertAlmostEqual(fleet["total_energy_kwh"], 1.205, places=8)
        self.assertTrue(fleet["is_estimated"])

    def test_invalid_inputs_rejected(self) -> None:
        """Verify negative CPU, >100% CPU, negative power, max<idle, and <=0 duration fail."""
        estimator = EnergyEstimator()
        for bad_payload in [
            {"server_id": "s1", "cpu_usage": -5.0, "idle_power_watts": 80, "max_power_watts": 200, "duration_hours": 1},
            {"server_id": "s1", "cpu_usage": 110.0, "idle_power_watts": 80, "max_power_watts": 200, "duration_hours": 1},
            {"server_id": "s1", "cpu_usage": 50.0, "idle_power_watts": -10, "max_power_watts": 200, "duration_hours": 1},
            {"server_id": "s1", "cpu_usage": 50.0, "idle_power_watts": 220, "max_power_watts": 180, "duration_hours": 1},
            {"server_id": "s1", "cpu_usage": 50.0, "idle_power_watts": 80, "max_power_watts": 200, "duration_hours": 0},
        ]:
            with self.assertRaises(EnergyEstimationError):
                estimator.estimate(bad_payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)

