"""Unit tests for the GreenOps Scenario Simulator inside `optimization/tests/`.

Covers:
    - Workload consolidation (10 servers @ 15% CPU, 30% RAM example)
    - Server rightsizing
    - Over-provisioned resource reduction
    - CPU & Memory utilization optimization
    - Capacity planning
    - Energy savings, carbon reduction, and electricity cost savings verification
    - Capacity safety checks (preventing decommissioning based on low CPU alone when RAM is high)
    - Insufficient capacity rejection (> 100% projected utilization)
    - Invalid scenario inputs and missing hardware information
"""

import json
from pathlib import Path
import sys
import unittest

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.scenarios import (
    SCENARIO_CAPACITY_PLANNING,
    SCENARIO_CPU_OPTIMIZATION,
    SCENARIO_MEMORY_OPTIMIZATION,
    SCENARIO_OVERPROVISIONED_REDUCTION,
    SCENARIO_SERVER_RIGHTSIZING,
    SCENARIO_WORKLOAD_CONSOLIDATION,
    ScenarioSimulationError,
    simulate_scenario,
)


class TestScenarioSimulatorSuite(unittest.TestCase):
    """Comprehensive tests for `optimization.scenarios.simulator`."""

    def test_workload_consolidation_ten_server_example(self) -> None:
        """Verify 10 servers @ 15% CPU, 30% RAM consolidates safely with energy, carbon, and cost savings."""
        payload = {
            "scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION,
            "active_servers": 10,
            "cpu_usage": 15.0,
            "ram_usage": 30.0,
            "disk_usage": 20.0,
            "hardware_profile": "standard_rack",  # 80W idle, 200W max
            "duration_hours": 10.0,
            "pue": 1.2,
            "carbon_intensity": 0.5,
            "electricity_cost_per_kwh": 0.15,
        }
        res = simulate_scenario(payload)

        # Ensure output is strictly JSON-serializable and marked as simulated
        json_str = json.dumps(res)
        self.assertIsInstance(json_str, str)
        self.assertTrue(res["is_simulated"])
        self.assertEqual(res["data_category"], "simulated_projection")
        self.assertTrue(res["is_safe_to_apply"])

        # Total CPU demand = 150% (needs >= 2 servers at 75% max_safe_cpu)
        # Total RAM demand = 300% (needs ceil(300 / 80) = 4 servers at 80% max_safe_ram)
        # Verify simulator respected RAM constraint and consolidated to 4 servers (not 2!)
        self.assertEqual(res["baseline"]["active_servers"], 10)
        self.assertEqual(res["proposed"]["active_servers"], 4)
        self.assertEqual(
            res["projected_savings"]["servers_consolidated_or_decommissioned"], 6
        )

        # Baseline per server: P = 80 + 120 * 0.15 = 98W; 10 servers * 10h = 9.8 kWh IT -> * 1.2 PUE = 11.76 kWh facility
        # Proposed per server (4 servers @ 37.5% CPU): P = 80 + 120 * 0.375 = 125W; 4 servers * 10h = 5.0 kWh IT -> * 1.2 PUE = 6.0 kWh facility
        # Facility energy savings = 11.76 - 6.0 = 5.76 kWh (48.9796%)
        # Carbon reduction = 5.76 * 0.5 = 2.88 kg CO2e
        # Cost savings = 5.76 * 0.15 = 0.864
        savings = res["projected_savings"]
        self.assertAlmostEqual(savings["current_facility_energy_kwh"], 11.76, places=6)
        self.assertAlmostEqual(savings["proposed_facility_energy_kwh"], 6.0, places=6)
        self.assertAlmostEqual(savings["energy_savings_kwh"], 5.76, places=6)
        self.assertAlmostEqual(savings["carbon_reduction_kg"], 2.88, places=6)
        self.assertAlmostEqual(
            savings["potential_electricity_cost_savings"], 0.864, places=6
        )

    def test_never_decommission_on_low_cpu_when_ram_is_high(self) -> None:
        """Servers with low CPU (10%) but high RAM (75%) must NOT be consolidated into fewer servers."""
        payload = {
            "scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION,
            "active_servers": 4,
            "cpu_usage": 10.0,
            "ram_usage": 75.0,  # Total RAM = 300%; max_safe_ram = 80% -> requires ceil(300/80) = 4 servers
            "disk_usage": 30.0,
            "hardware_profile": "standard_rack",
        }
        res = simulate_scenario(payload)
        self.assertEqual(res["proposed"]["active_servers"], 4)
        self.assertEqual(
            res["projected_savings"]["servers_consolidated_or_decommissioned"], 0
        )

    def test_server_rightsizing_scenario(self) -> None:
        """Verify server rightsizing from standard_rack (80-200W) to edge_micro (25-65W)."""
        payload = {
            "scenario_type": SCENARIO_SERVER_RIGHTSIZING,
            "active_servers": 2,
            "cpu_usage": 20.0,
            "ram_usage": 25.0,
            "hardware_profile": "standard_rack",
            "duration_hours": 5.0,
            "pue": 1.0,
            "carbon_intensity": 0.5,
            "proposed_changes": {
                "target_hardware_profile": "edge_micro",
                "capacity_scale_factor": 0.5,
            },
        }
        res = simulate_scenario(payload)
        self.assertTrue(res["is_safe_to_apply"])
        self.assertGreater(res["projected_savings"]["energy_savings_kwh"], 0.0)
        self.assertGreater(res["projected_savings"]["carbon_reduction_kg"], 0.0)

    def test_cpu_memory_overprovisioned_and_capacity_planning_scenarios(self) -> None:
        """Verify remaining required scenario types execute accurately."""
        for stype, changes in [
            (SCENARIO_OVERPROVISIONED_REDUCTION, {"decommission_servers": 2}),
            (SCENARIO_CPU_OPTIMIZATION, {"cpu_reduction_percent": 30.0}),
            (
                SCENARIO_MEMORY_OPTIMIZATION,
                {"ram_reduction_percent": 50.0, "consolidate_after_memory_optimization": True},
            ),
            (
                SCENARIO_CAPACITY_PLANNING,
                {"workload_growth_percent": 40.0, "additional_servers": 2},
            ),
        ]:
            with self.subTest(scenario_type=stype):
                res = simulate_scenario(
                    {
                        "scenario_type": stype,
                        "active_servers": 6,
                        "cpu_usage": 25.0,
                        "ram_usage": 35.0,
                        "hardware_profile": "standard_rack",
                        "proposed_changes": changes,
                    }
                )
                self.assertEqual(res["scenario_type"], stype)
                self.assertTrue(res["is_simulated"])

    def test_capacity_violation_warning_and_insufficient_capacity_rejection(self) -> None:
        """Verify unsafe consolidation flags capacity risk, and >100% utilization raises error."""
        # Requesting 2 servers when 10 servers @ 15% CPU = 150% total CPU -> 75% CPU,
        # and 10 servers @ 18% RAM = 180% total RAM -> 90% RAM (> 80% max_safe_ram, but <= 100%)
        unsafe_res = simulate_scenario(
            {
                "scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION,
                "active_servers": 10,
                "cpu_usage": 15.0,
                "ram_usage": 18.0,
                "disk_usage": 12.0,
                "max_safe_ram_percent": 80.0,
                "proposed_changes": {"target_active_servers": 2},
            }
        )
        self.assertFalse(unsafe_res["is_safe_to_apply"])
        self.assertIn(unsafe_res["capacity_risk_level"], ("High", "Critical"))
        self.assertTrue(
            any("CAPACITY VIOLATION" in w for w in unsafe_res["risks_and_warnings"])
        )

        # Requesting 1 server when total CPU demand is 150% (> 100% physical limit) must raise error
        with self.assertRaises(ScenarioSimulationError):
            simulate_scenario(
                {
                    "scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION,
                    "active_servers": 10,
                    "cpu_usage": 15.0,
                    "ram_usage": 30.0,
                    "proposed_changes": {"target_active_servers": 1},
                }
            )

    def test_invalid_scenario_inputs_and_missing_hardware_info(self) -> None:
        """Verify invalid scenario types, negative values, and unknown hardware profiles fail."""
        for bad_input in [
            {"scenario_type": "invalid_type", "active_servers": 2, "cpu_usage": 20, "ram_usage": 20},
            {"scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION, "active_servers": 0, "cpu_usage": 20, "ram_usage": 20},
            {"scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION, "active_servers": 2, "cpu_usage": -10, "ram_usage": 20},
            {"scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION, "active_servers": 2, "cpu_usage": 20, "ram_usage": 20, "hardware_profile": "unknown_hw"},
            {"scenario_type": SCENARIO_WORKLOAD_CONSOLIDATION, "active_servers": 2, "cpu_usage": 20, "ram_usage": 20, "pue": 0.5},
        ]:
            with self.assertRaises(ScenarioSimulationError):
                simulate_scenario(bad_input)


if __name__ == "__main__":
    unittest.main(verbosity=2)
