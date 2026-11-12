"""Unit tests for the GreenOps Carbon Calculation Engine inside `optimization/tests/`.

Covers:
    - Normal carbon calculation
    - Different carbon intensities
    - PUE adjustment (Mode A vs Mode B, and prevention of double PUE)
    - Zero energy consumption
    - Invalid values
    - Multiple servers (fleet carbon calculation) and scenario comparison
"""

from pathlib import Path
import sys
import unittest

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from optimization.carbon import (
    CarbonCalculationError,
    CarbonCalculator,
    calculate_carbon_emissions,
    calculate_fleet_carbon_emissions,
    compare_carbon_scenarios,
)


class TestCarbonEngineSuite(unittest.TestCase):
    """Comprehensive tests for `optimization.carbon`."""

    def test_normal_and_zero_energy_carbon_calculation(self) -> None:
        """Verify normal and zero-energy carbon emission calculations."""
        res = calculate_carbon_emissions(
            server_id="srv_01",
            energy_kwh=0.14,
            carbon_intensity=0.7,
            region="example_region",
            energy_scope="it_only",
            pue=1.5,
        )
        self.assertEqual(res["facility_energy_kwh"], 0.21)
        self.assertEqual(res["carbon_emissions_kg"], 0.147)
        self.assertEqual(res["carbon_emissions_g"], 147)
        self.assertTrue(res["is_estimated"])

        zero_res = calculate_carbon_emissions(
            server_id="srv_zero",
            energy_kwh=0.0,
            carbon_intensity=0.7,
            region="example_region",
            energy_scope="it_only",
            pue=1.5,
        )
        self.assertEqual(zero_res["carbon_emissions_kg"], 0.0)
        self.assertEqual(zero_res["carbon_emissions_g"], 0)

    def test_different_carbon_intensities_and_pue_modes(self) -> None:
        """Verify Mode A (facility_included) vs Mode B (it_only) and double-PUE prevention."""
        mode_a = calculate_carbon_emissions(
            server_id="srv_a",
            energy_kwh=1.0,
            carbon_intensity=0.4,
            region="medium_carbon_grid_example",
            energy_scope="facility_included",
        )
        self.assertEqual(mode_a["facility_energy_kwh"], 1.0)
        self.assertEqual(mode_a["carbon_emissions_kg"], 0.4)

        # Double PUE must be rejected when energy_scope == 'facility_included'
        with self.assertRaises(CarbonCalculationError):
            calculate_carbon_emissions(
                server_id="srv_a",
                energy_kwh=1.0,
                carbon_intensity=0.4,
                energy_scope="facility_included",
                pue=1.3,
            )

    def test_multiple_servers_and_scenario_comparison(self) -> None:
        """Verify fleet carbon aggregation and baseline-vs-proposed comparison."""
        baseline_fleet = calculate_fleet_carbon_emissions(
            [
                {"server_id": "s1", "energy_kwh": 2.0},
                {"server_id": "s2", "energy_kwh": 3.0},
            ],
            default_carbon_intensity=0.5,
            default_pue=1.2,
            default_energy_scope="it_only",
        )
        # Total IT energy = 5.0 kWh; Facility energy = 6.0 kWh; Carbon = 3.0 kg (3000 g)
        self.assertEqual(baseline_fleet["resource_count"], 2)
        self.assertEqual(baseline_fleet["total_energy_kwh"], 5.0)
        self.assertEqual(baseline_fleet["total_facility_energy_kwh"], 6.0)
        self.assertEqual(baseline_fleet["total_carbon_emissions_kg"], 3.0)
        self.assertEqual(baseline_fleet["total_carbon_emissions_g"], 3000)

        proposed_fleet = calculate_fleet_carbon_emissions(
            [{"server_id": "s1", "energy_kwh": 3.0}],
            default_carbon_intensity=0.5,
            default_pue=1.2,
            default_energy_scope="it_only",
        )
        # Facility energy = 3.6 kWh; Carbon = 1.8 kg
        comparison = compare_carbon_scenarios(baseline_fleet, proposed_fleet)
        self.assertEqual(comparison["carbon_reduction_kg"], 1.2)
        self.assertEqual(comparison["carbon_reduction_g"], 1200)
        self.assertEqual(comparison["carbon_reduction_percent"], 40.0)
        self.assertTrue(comparison["is_simulated"])

    def test_invalid_values_rejected(self) -> None:
        """Verify negative energy, negative intensity, invalid PUE, and bad scope fail."""
        calc = CarbonCalculator()
        for bad in [
            {"server_id": "s1", "energy_kwh": -1.0, "carbon_intensity": 0.5},
            {"server_id": "s1", "energy_kwh": 1.0, "carbon_intensity": -0.5},
            {"server_id": "s1", "energy_kwh": 1.0, "carbon_intensity": 0.5, "pue": 0.8},
            {"server_id": "s1", "energy_kwh": 1.0, "carbon_intensity": 0.5, "energy_scope": "invalid"},
        ]:
            with self.assertRaises(CarbonCalculationError):
                calc.calculate(bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)

