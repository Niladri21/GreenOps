"""Unit tests for the GreenOps Energy Estimation Engine (`optimization.energy`).

Covers:
    - 0% CPU utilization
    - 25% CPU utilization
    - 50% CPU utilization
    - 100% CPU utilization
    - Different server power configurations and profiles
    - Invalid CPU utilization (< 0, > 100, NaN, inf, wrong type)
    - Invalid power assumptions (negative idle/max, max < idle, NaN, inf)
    - Invalid duration (0, negative, NaN, inf, wrong type)
    - Missing inputs and invalid payloads
    - Numerical accuracy and determinism
"""

import math
import unittest

try:
    import pytest
except ImportError:  # pragma: no cover
    pytest = None  # type: ignore[assignment]

try:
    from .cloud_energy import apply_pue_overhead
    from .estimator import (
        EnergyEstimationError,
        EnergyEstimationResult,
        EnergyEstimator,
        estimate_energy,
        validate_energy_input,
    )
    from .hardware_profiles import (
        DEFAULT_HARDWARE_PROFILES,
        HardwarePowerProfile,
        get_hardware_profile,
    )
    from .power_models import (
        CALCULATION_METHOD_LINEAR_CPU,
        calculate_energy_kwh,
        calculate_linear_power_watts,
        cpu_percentage_to_fraction,
    )
except ImportError:
    from cloud_energy import apply_pue_overhead  # type: ignore[no-redef]
    from estimator import (  # type: ignore[no-redef]
        EnergyEstimationError,
        EnergyEstimationResult,
        EnergyEstimator,
        estimate_energy,
        validate_energy_input,
    )
    from hardware_profiles import (  # type: ignore[no-redef]
        DEFAULT_HARDWARE_PROFILES,
        HardwarePowerProfile,
        get_hardware_profile,
    )
    from power_models import (  # type: ignore[no-redef]
        CALCULATION_METHOD_LINEAR_CPU,
        calculate_energy_kwh,
        calculate_linear_power_watts,
        cpu_percentage_to_fraction,
    )


class TestEnergyEstimationEngine(unittest.TestCase):
    """Comprehensive test suite for the Energy Estimation Engine."""

    # ------------------------------------------------------------------
    # 1. Standard CPU Utilization Levels (0%, 25%, 50%, 100%)
    # ------------------------------------------------------------------

    def test_zero_percent_cpu_utilization(self) -> None:
        """At 0% CPU utilization, estimated power must equal idle power."""
        result = estimate_energy(
            {
                "server_id": "server_001",
                "cpu_usage": 0.0,
                "idle_power_watts": 80,
                "max_power_watts": 200,
                "duration_hours": 1,
            }
        )
        self.assertEqual(result["estimated_power_watts"], 80.0)
        self.assertEqual(result["energy_kwh"], 0.08)
        self.assertEqual(result["cpu_usage"], 0.0)
        self.assertTrue(result["is_estimated"])
        self.assertEqual(result["calculation_method"], CALCULATION_METHOD_LINEAR_CPU)

    def test_twenty_five_percent_cpu_utilization(self) -> None:
        """At 25% CPU utilization: P = 80 + (200 - 80) * 0.25 = 110 W, E = 0.11 kWh."""
        result = estimate_energy(
            {
                "server_id": "server_001",
                "cpu_usage": 25.0,
                "idle_power_watts": 80,
                "max_power_watts": 200,
                "duration_hours": 1,
            }
        )
        self.assertAlmostEqual(result["estimated_power_watts"], 110.0, places=9)
        self.assertAlmostEqual(result["energy_kwh"], 0.11, places=9)

    def test_fifty_percent_cpu_utilization(self) -> None:
        """At 50% CPU utilization: P = 80 + (200 - 80) * 0.50 = 140 W, E = 0.14 kWh."""
        result = estimate_energy(
            {
                "server_id": "server_001",
                "cpu_usage": 50.0,
                "idle_power_watts": 80,
                "max_power_watts": 200,
                "duration_hours": 1,
            }
        )
        self.assertAlmostEqual(result["estimated_power_watts"], 140.0, places=9)
        self.assertAlmostEqual(result["energy_kwh"], 0.14, places=9)

    def test_one_hundred_percent_cpu_utilization(self) -> None:
        """At 100% CPU utilization, estimated power must equal max power."""
        result = estimate_energy(
            {
                "server_id": "server_001",
                "cpu_usage": 100.0,
                "idle_power_watts": 80,
                "max_power_watts": 200,
                "duration_hours": 1,
            }
        )
        self.assertAlmostEqual(result["estimated_power_watts"], 200.0, places=9)
        self.assertAlmostEqual(result["energy_kwh"], 0.2, places=9)

    def test_reference_example_from_specification(self) -> None:
        """Verify exact match with the specification example (45.5% CPU, 80W-200W, 1h)."""
        payload = {
            "server_id": "server_001",
            "cpu_usage": 45.5,
            "idle_power_watts": 80,
            "max_power_watts": 200,
            "duration_hours": 1,
        }
        expected = {
            "server_id": "server_001",
            "cpu_usage": 45.5,
            "estimated_power_watts": 134.6,
            "energy_kwh": 0.1346,
            "duration_hours": 1,
            "calculation_method": "linear_cpu_power_estimation",
            "data_source": "simulated",
            "is_estimated": True,
        }
        result = estimate_energy(payload)
        self.assertEqual(result, expected)

    # ------------------------------------------------------------------
    # 2. Different Server Power Configurations & Hardware Profiles
    # ------------------------------------------------------------------

    def test_different_server_power_configurations(self) -> None:
        """Verify calculations across micro, standard, compute, and high-density configs."""
        configs = [
            # (idle_w, max_w, cpu_pct, hours, expected_p_w, expected_e_kwh)
            (25.0, 65.0, 50.0, 2.0, 45.0, 0.09),
            (120.0, 350.0, 40.0, 5.0, 212.0, 1.06),
            (200.0, 600.0, 75.0, 24.0, 500.0, 12.0),
            (0.0, 150.0, 20.0, 10.0, 30.0, 0.3),
            (100.0, 100.0, 85.0, 4.0, 100.0, 0.4),  # Constant power server (P_idle == P_max)
        ]
        for idle_w, max_w, cpu_pct, hours, exp_p, exp_e in configs:
            with self.subTest(idle=idle_w, max=max_w, cpu=cpu_pct, hours=hours):
                res = estimate_energy(
                    server_id="srv_cfg",
                    cpu_usage=cpu_pct,
                    idle_power_watts=idle_w,
                    max_power_watts=max_w,
                    duration_hours=hours,
                )
                self.assertAlmostEqual(res["estimated_power_watts"], exp_p, places=9)
                self.assertAlmostEqual(res["energy_kwh"], exp_e, places=9)

    def test_configurable_hardware_profiles_via_estimator(self) -> None:
        """Test EnergyEstimator with built-in and custom server type profiles."""
        estimator = EnergyEstimator()

        # Built-in profile: compute_intensive (idle=120, max=350)
        res_builtin = estimator.estimate(
            server_id="srv_compute_01",
            cpu_usage=50.0,
            duration_hours=2.0,
            server_type="compute_intensive",
        )
        # P = 120 + (350 - 120) * 0.5 = 235 W; E = (235 * 2) / 1000 = 0.47 kWh
        self.assertEqual(res_builtin["estimated_power_watts"], 235.0)
        self.assertEqual(res_builtin["energy_kwh"], 0.47)

        # Register custom GPU server profile
        custom_gpu = HardwarePowerProfile(
            profile_name="gpu_node_a100",
            idle_power_watts=300.0,
            max_power_watts=1100.0,
            description="Multi-GPU training server",
        )
        estimator.register_profile(custom_gpu)
        res_custom = estimator.estimate_model(
            server_id="srv_gpu_01",
            cpu_usage=25.0,
            duration_hours=4.0,
            server_type="gpu_node_a100",
        )
        self.assertIsInstance(res_custom, EnergyEstimationResult)
        # P = 300 + (1100 - 300) * 0.25 = 500 W; E = (500 * 4) / 1000 = 2.0 kWh
        self.assertEqual(res_custom.estimated_power_watts, 500.0)
        self.assertEqual(res_custom.energy_kwh, 2.0)

    def test_unknown_hardware_profile_raises_error(self) -> None:
        """Requesting a non-existent server_type must raise EnergyEstimationError."""
        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="srv_01",
                cpu_usage=50.0,
                duration_hours=1.0,
                server_type="non_existent_profile",
            )

    # ------------------------------------------------------------------
    # 3. Invalid CPU Utilization
    # ------------------------------------------------------------------

    def test_invalid_cpu_utilization_out_of_bounds(self) -> None:
        """CPU utilization below 0 or above 100 must be rejected."""
        for bad_cpu in (-0.0001, -1, -50.0, 100.0001, 101, 250.0):
            with self.subTest(bad_cpu=bad_cpu):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=bad_cpu,
                        idle_power_watts=80,
                        max_power_watts=200,
                        duration_hours=1,
                    )

    def test_invalid_cpu_utilization_nan_and_inf(self) -> None:
        """NaN and infinite CPU utilization values must be rejected."""
        for special_val in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(special_val=special_val):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=special_val,
                        idle_power_watts=80,
                        max_power_watts=200,
                        duration_hours=1,
                    )

    def test_invalid_cpu_utilization_types(self) -> None:
        """Non-numeric or boolean CPU utilization inputs must be rejected."""
        for invalid_type in ("45.5", None, True, False, [50], {"cpu": 50}):
            with self.subTest(invalid_type=invalid_type):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=invalid_type,
                        idle_power_watts=80,
                        max_power_watts=200,
                        duration_hours=1,
                    )

    # ------------------------------------------------------------------
    # 4. Invalid Power Assumptions
    # ------------------------------------------------------------------

    def test_negative_idle_or_max_power_rejected(self) -> None:
        """Negative idle power or negative max power must raise EnergyEstimationError."""
        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="server_001",
                cpu_usage=50.0,
                idle_power_watts=-10.0,
                max_power_watts=200.0,
                duration_hours=1.0,
            )

        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="server_001",
                cpu_usage=50.0,
                idle_power_watts=80.0,
                max_power_watts=-200.0,
                duration_hours=1.0,
            )

    def test_max_power_lower_than_idle_power_rejected(self) -> None:
        """max_power_watts < idle_power_watts must raise EnergyEstimationError."""
        with self.assertRaises(EnergyEstimationError):
            estimate_energy(
                server_id="server_001",
                cpu_usage=50.0,
                idle_power_watts=200.0,
                max_power_watts=150.0,
                duration_hours=1.0,
            )

    def test_power_nan_inf_and_invalid_types_rejected(self) -> None:
        """NaN, infinity, booleans, and strings for power inputs must be rejected."""
        for bad_val in (float("nan"), float("inf"), float("-inf"), "80", True, None):
            with self.subTest(bad_idle=bad_val):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=50.0,
                        idle_power_watts=bad_val,
                        max_power_watts=200.0,
                        duration_hours=1.0,
                    )
            with self.subTest(bad_max=bad_val):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=50.0,
                        idle_power_watts=80.0,
                        max_power_watts=bad_val,
                        duration_hours=1.0,
                    )

    def test_hardware_profile_dataclass_validation(self) -> None:
        """HardwarePowerProfile must validate non-negative and max >= idle constraints."""
        with self.assertRaises(ValueError):
            HardwarePowerProfile("bad_neg_idle", idle_power_watts=-5.0, max_power_watts=100.0)
        with self.assertRaises(ValueError):
            HardwarePowerProfile("bad_neg_max", idle_power_watts=50.0, max_power_watts=-10.0)
        with self.assertRaises(ValueError):
            HardwarePowerProfile("bad_inverted", idle_power_watts=250.0, max_power_watts=100.0)

    # ------------------------------------------------------------------
    # 5. Invalid Duration & Missing Inputs
    # ------------------------------------------------------------------

    def test_invalid_duration_zero_or_negative(self) -> None:
        """Zero or negative duration_hours must raise EnergyEstimationError."""
        for bad_duration in (0, 0.0, -0.001, -1, -24.0):
            with self.subTest(bad_duration=bad_duration):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=50.0,
                        idle_power_watts=80.0,
                        max_power_watts=200.0,
                        duration_hours=bad_duration,
                    )

    def test_invalid_duration_nan_inf_and_types(self) -> None:
        """NaN, infinite, boolean, or string duration must raise EnergyEstimationError."""
        for bad_duration in (float("nan"), float("inf"), float("-inf"), "1", True, None):
            with self.subTest(bad_duration=bad_duration):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id="server_001",
                        cpu_usage=50.0,
                        idle_power_watts=80.0,
                        max_power_watts=200.0,
                        duration_hours=bad_duration,
                    )

    def test_missing_inputs_and_invalid_server_id(self) -> None:
        """Missing fields or empty/non-string server_id must raise EnergyEstimationError."""
        with self.assertRaises(EnergyEstimationError):
            estimate_energy({})

        for bad_id in (None, "", "   ", 12345, True):
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(EnergyEstimationError):
                    estimate_energy(
                        server_id=bad_id,
                        cpu_usage=50.0,
                        idle_power_watts=80.0,
                        max_power_watts=200.0,
                        duration_hours=1.0,
                    )

        with self.assertRaises(EnergyEstimationError):
            estimate_energy(["not_a_dict"])  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # 6. Numerical Accuracy, Determinism & PUE Helper
    # ------------------------------------------------------------------

    def test_numerical_accuracy_and_determinism(self) -> None:
        """Verify exact floating-point accuracy and deterministic repeated outputs."""
        payload = {
            "server_id": "server_precision",
            "cpu_usage": 33.3333,
            "idle_power_watts": 75.5,
            "max_power_watts": 225.5,
            "duration_hours": 2.5,
        }
        # Manual formula:
        # U = 0.333333
        # P = 75.5 + (225.5 - 75.5) * 0.333333 = 75.5 + 150.0 * 0.333333 = 125.49995 W
        # E = (125.49995 * 2.5) / 1000 = 0.313749875 kWh
        first_run = estimate_energy(payload)
        second_run = estimate_energy(payload)

        self.assertEqual(first_run, second_run)
        self.assertAlmostEqual(first_run["estimated_power_watts"], 125.49995, places=8)
        self.assertAlmostEqual(first_run["energy_kwh"], 0.313749875, places=9)

    def test_cloud_energy_pue_helper(self) -> None:
        """Verify optional PUE overhead helper in cloud_energy.py."""
        self.assertAlmostEqual(apply_pue_overhead(0.1346, pue=1.2), 0.16152, places=8)
        self.assertEqual(apply_pue_overhead(0.0, pue=1.5), 0.0)
        with self.assertRaises(ValueError):
            apply_pue_overhead(1.0, pue=0.95)
        with self.assertRaises(ValueError):
            apply_pue_overhead(-0.5, pue=1.2)
        with self.assertRaises(TypeError):
            apply_pue_overhead(True, pue=1.2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

