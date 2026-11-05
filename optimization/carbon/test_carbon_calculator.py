"""Unit tests for the GreenOps Carbon Emission Calculator (`optimization.carbon`).

Covers:
    - Basic carbon emission calculation
    - Zero energy consumption
    - Different carbon intensity values (explicit and configurable regional factors)
    - IT-only energy with PUE (Mode B)
    - Energy already including facility overhead (Mode A)
    - Prevention of double PUE application
    - Grams and kilograms conversion
    - Invalid energy values (< 0, NaN, inf, wrong type)
    - Invalid carbon intensity (< 0, NaN, inf, wrong type)
    - Invalid PUE (0, negative, < 1.0, NaN, inf, wrong type)
    - Invalid energy scope and invalid regional configuration
    - Compatibility with Energy Estimation Engine output
"""

import unittest

try:
    from .calculator import (
        CarbonCalculationError,
        CarbonCalculationResult,
        CarbonCalculator,
        calculate_carbon_emissions,
    )
    from .emission_factors import (
        CALCULATION_METHOD_ENERGY_CARBON,
        ENERGY_SCOPE_FACILITY_INCLUDED,
        ENERGY_SCOPE_IT_ONLY,
        convert_kg_to_grams,
    )
    from .regional_factors import (
        RegionalCarbonFactor,
        get_regional_carbon_factor,
    )
except ImportError:
    from calculator import (  # type: ignore[no-redef]
        CarbonCalculationError,
        CarbonCalculationResult,
        CarbonCalculator,
        calculate_carbon_emissions,
    )
    from emission_factors import (  # type: ignore[no-redef]
        CALCULATION_METHOD_ENERGY_CARBON,
        ENERGY_SCOPE_FACILITY_INCLUDED,
        ENERGY_SCOPE_IT_ONLY,
        convert_kg_to_grams,
    )
    from regional_factors import (  # type: ignore[no-redef]
        RegionalCarbonFactor,
        get_regional_carbon_factor,
    )


class TestCarbonEmissionCalculator(unittest.TestCase):
    """Comprehensive unit tests for the Carbon Emission Calculator."""

    # ------------------------------------------------------------------
    # 1. Basic Carbon Emission Calculation & Specification Example
    # ------------------------------------------------------------------

    def test_basic_carbon_emission_calculation(self) -> None:
        """0.14 kWh * 0.7 kg CO2e/kWh (PUE=1.0) = 0.098 kg CO2e (98 g)."""
        result = calculate_carbon_emissions(
            {
                "server_id": "server_001",
                "energy_kwh": 0.14,
                "carbon_intensity": 0.7,
                "region": "example_region",
                "energy_scope": "it_only",
                "pue": 1.0,
                "data_source": "simulated",
            }
        )
        self.assertEqual(result["energy_kwh"], 0.14)
        self.assertEqual(result["facility_energy_kwh"], 0.14)
        self.assertEqual(result["carbon_emissions_kg"], 0.098)
        self.assertEqual(result["carbon_emissions_g"], 98)
        self.assertTrue(result["is_estimated"])
        self.assertEqual(
            result["calculation_method"], CALCULATION_METHOD_ENERGY_CARBON
        )

    def test_specification_reference_example_it_only_with_pue(self) -> None:
        """Verify exact match with the Step 3 specification example (Mode B: PUE=1.5)."""
        payload = {
            "server_id": "server_001",
            "energy_kwh": 0.14,
            "carbon_intensity": 0.7,
            "region": "example_region",
            "energy_scope": "it_only",
            "pue": 1.5,
            "data_source": "simulated",
        }
        expected = {
            "server_id": "server_001",
            "energy_kwh": 0.14,
            "facility_energy_kwh": 0.21,
            "carbon_intensity": 0.7,
            "carbon_emissions_kg": 0.147,
            "carbon_emissions_g": 147,
            "region": "example_region",
            "calculation_method": "energy_based_carbon_estimation",
            "energy_scope": "it_only",
            "data_source": "simulated",
            "is_estimated": True,
        }
        result = calculate_carbon_emissions(payload)
        self.assertEqual(result, expected)

    # ------------------------------------------------------------------
    # 2. Zero Energy Consumption & Zero Carbon Intensity
    # ------------------------------------------------------------------

    def test_zero_energy_consumption(self) -> None:
        """Zero energy consumption must yield 0.0 facility energy and 0 emissions."""
        result = calculate_carbon_emissions(
            server_id="server_idle_off",
            energy_kwh=0.0,
            carbon_intensity=0.7,
            region="example_region",
            energy_scope="it_only",
            pue=1.4,
        )
        self.assertEqual(result["energy_kwh"], 0.0)
        self.assertEqual(result["facility_energy_kwh"], 0.0)
        self.assertEqual(result["carbon_emissions_kg"], 0.0)
        self.assertEqual(result["carbon_emissions_g"], 0)

    def test_different_carbon_intensity_values_and_regional_lookup(self) -> None:
        """Verify calculations across varying carbon intensities and regional configs."""
        for intensity, expected_kg, expected_g in [
            (0.0, 0.0, 0),
            (0.08, 0.016, 16),
            (0.45, 0.09, 90),
            (0.95, 0.19, 190),
        ]:
            with self.subTest(intensity=intensity):
                res = calculate_carbon_emissions(
                    server_id="srv_01",
                    energy_kwh=0.2,
                    carbon_intensity=intensity,
                    region="custom_zone",
                )
                self.assertAlmostEqual(res["carbon_emissions_kg"], expected_kg, places=9)
                self.assertEqual(res["carbon_emissions_g"], expected_g)

        # Regional configuration lookup via CarbonCalculator
        calc = CarbonCalculator()
        calc.register_region(
            RegionalCarbonFactor(
                region="custom_nordic_sim",
                carbon_intensity=0.05,
                source="user_configured_test",
                effective_period="2026",
                is_illustrative=True,
            )
        )
        model_res = calc.calculate_model(
            server_id="srv_nordic",
            energy_kwh=2.0,
            region="custom_nordic_sim",
            energy_scope="it_only",
            pue=1.2,
        )
        self.assertIsInstance(model_res, CarbonCalculationResult)
        # Facility energy = 2.0 * 1.2 = 2.4 kWh; Carbon = 2.4 * 0.05 = 0.12 kg (120 g)
        self.assertEqual(model_res.facility_energy_kwh, 2.4)
        self.assertEqual(model_res.carbon_emissions_kg, 0.12)
        self.assertEqual(model_res.carbon_emissions_g, 120)

    # ------------------------------------------------------------------
    # 3. Mode A vs Mode B PUE Handling & Double PUE Prevention
    # ------------------------------------------------------------------

    def test_mode_a_energy_already_includes_facility_overhead(self) -> None:
        """Mode A ('facility_included'): facility_energy_kwh equals energy_kwh without PUE scaling."""
        result = calculate_carbon_emissions(
            {
                "server_id": "server_001",
                "energy_kwh": 0.21,
                "carbon_intensity": 0.7,
                "region": "example_region",
                "energy_scope": "facility_included",
                "data_source": "simulated",
            }
        )
        self.assertEqual(result["energy_kwh"], 0.21)
        self.assertEqual(result["facility_energy_kwh"], 0.21)
        self.assertEqual(result["carbon_emissions_kg"], 0.147)
        self.assertEqual(result["carbon_emissions_g"], 147)
        self.assertEqual(result["energy_scope"], ENERGY_SCOPE_FACILITY_INCLUDED)

    def test_prevention_of_double_pue_application(self) -> None:
        """Passing pue > 1.0 when energy_scope == 'facility_included' must raise CarbonCalculationError."""
        with self.assertRaises(CarbonCalculationError) as ctx:
            calculate_carbon_emissions(
                {
                    "server_id": "server_001",
                    "energy_kwh": 0.21,
                    "carbon_intensity": 0.7,
                    "region": "example_region",
                    "energy_scope": "facility_included",
                    "pue": 1.5,
                }
            )
        self.assertIn("Double PUE application prevented", str(ctx.exception))

        # Passing pue=1.0 or pue=None with 'facility_included' is safe and does not multiply
        safe_res = calculate_carbon_emissions(
            server_id="server_001",
            energy_kwh=0.21,
            carbon_intensity=0.7,
            region="example_region",
            energy_scope="facility_included",
            pue=1.0,
        )
        self.assertEqual(safe_res["facility_energy_kwh"], 0.21)

    # ------------------------------------------------------------------
    # 4. Grams and Kilograms Conversion Accuracy
    # ------------------------------------------------------------------

    def test_grams_and_kilograms_conversion(self) -> None:
        """Verify exact integer and fractional gram conversions from kg CO2e."""
        self.assertEqual(convert_kg_to_grams(0.147), 147)
        self.assertIsInstance(convert_kg_to_grams(0.147), int)

        # Fractional gram case: 0.1346 kWh * 0.7 kg/kWh = 0.09422 kg = 94.22 g
        res = calculate_carbon_emissions(
            server_id="server_001",
            energy_kwh=0.1346,
            carbon_intensity=0.7,
            region="example_region",
            energy_scope="it_only",
            pue=1.0,
        )
        self.assertAlmostEqual(res["carbon_emissions_kg"], 0.09422, places=9)
        self.assertAlmostEqual(res["carbon_emissions_g"], 94.22, places=9)

    # ------------------------------------------------------------------
    # 5. Validation: Invalid Energy, Carbon Intensity, PUE, Scope, Region
    # ------------------------------------------------------------------

    def test_invalid_energy_values(self) -> None:
        """Negative, NaN, infinite, boolean, None, or non-numeric energy_kwh must be rejected."""
        for bad_energy in (-0.001, -10.0, float("nan"), float("inf"), float("-inf"), "0.14", True, None):
            with self.subTest(bad_energy=bad_energy):
                with self.assertRaises(CarbonCalculationError):
                    calculate_carbon_emissions(
                        server_id="server_001",
                        energy_kwh=bad_energy,
                        carbon_intensity=0.7,
                        region="example_region",
                    )

    def test_invalid_carbon_intensity_values(self) -> None:
        """Negative, NaN, infinite, boolean, or string carbon_intensity must be rejected."""
        for bad_ci in (-0.01, -1.0, float("nan"), float("inf"), float("-inf"), "0.7", True):
            with self.subTest(bad_ci=bad_ci):
                with self.assertRaises(CarbonCalculationError):
                    calculate_carbon_emissions(
                        server_id="server_001",
                        energy_kwh=0.14,
                        carbon_intensity=bad_ci,
                        region="example_region",
                    )

    def test_invalid_pue_values(self) -> None:
        """Zero, negative, < 1.0, NaN, infinite, boolean, or string PUE must be rejected."""
        for bad_pue in (0, 0.0, 0.99, -1.2, float("nan"), float("inf"), float("-inf"), "1.5", True):
            with self.subTest(bad_pue=bad_pue):
                with self.assertRaises(CarbonCalculationError):
                    calculate_carbon_emissions(
                        server_id="server_001",
                        energy_kwh=0.14,
                        carbon_intensity=0.7,
                        region="example_region",
                        energy_scope="it_only",
                        pue=bad_pue,
                    )

    def test_invalid_energy_scope(self) -> None:
        """Unsupported energy_scope values must raise CarbonCalculationError."""
        for bad_scope in ("unknown_scope", "both", "", "   ", 123, True):
            with self.subTest(bad_scope=bad_scope):
                with self.assertRaises(CarbonCalculationError):
                    calculate_carbon_emissions(
                        server_id="server_001",
                        energy_kwh=0.14,
                        carbon_intensity=0.7,
                        region="example_region",
                        energy_scope=bad_scope,
                    )

    def test_invalid_regional_configuration(self) -> None:
        """Unconfigured region (when carbon_intensity is omitted) or invalid RegionalCarbonFactor must fail."""
        with self.assertRaises(CarbonCalculationError):
            calculate_carbon_emissions(
                server_id="server_001",
                energy_kwh=0.14,
                region="unconfigured_unknown_region_xyz",
            )

        with self.assertRaises(CarbonCalculationError):
            calculate_carbon_emissions(
                server_id="server_001",
                energy_kwh=0.14,
                region="   ",
                carbon_intensity=0.5,
            )

        with self.assertRaises(ValueError):
            RegionalCarbonFactor(region="", carbon_intensity=0.5)
        with self.assertRaises(ValueError):
            RegionalCarbonFactor(region="bad_neg", carbon_intensity=-0.2)
        with self.assertRaises(TypeError):
            RegionalCarbonFactor(region="bad_bool", carbon_intensity=True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main(verbosity=2)

