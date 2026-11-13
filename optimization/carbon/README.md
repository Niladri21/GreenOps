# GreenOps — Carbon Emission Calculator (`optimization/carbon`)

## 1. Purpose of the Calculator

The **Carbon Emission Calculator** converts estimated electrical energy consumption ($\text{kWh}$) into estimated operational carbon emissions ($\text{kg CO}_2\text{e}$ and $\text{g CO}_2\text{e}$) using configurable regional grid carbon intensity factors and explicit Power Usage Effectiveness (PUE) boundary modes.

It integrates directly with the output of the GreenOps Energy Estimation Engine (`optimization/energy/estimator.py`) while remaining completely self-contained and FastAPI-compatible.

---

## 2. Carbon Calculation Methodology

### Core Formula

$$\text{Carbon Emissions (kg CO}_2\text{e)} = \text{Facility Energy Consumption (kWh)} \times \text{Carbon Intensity (kg CO}_2\text{e/kWh)}$$

$$\text{Carbon Emissions (g CO}_2\text{e)} = \text{Carbon Emissions (kg CO}_2\text{e)} \times 1000$$

---

## 3. Carbon Intensity Explanation

**Grid Carbon Intensity** ($\text{kg CO}_2\text{e/kWh}$) measures the amount of greenhouse gas emissions (expressed as carbon dioxide equivalent) produced per kilowatt-hour of electricity generated on a power grid.

- Carbon intensity is **configurable** per calculation or via regional configuration (`RegionalCarbonFactor` in `regional_factors.py`), recording `region`, `carbon_intensity`, `source`, `effective_period`, and `is_illustrative`.
- Built-in regional entries (such as `"example_region": 0.7`) are **illustrative simulation values only** and must not be represented as verified real-world grid emission factors unless populated from an authoritative source (e.g., eGRID, Ember, IEA, or utility disclosures).

---

## 4. PUE Explanation: IT Energy vs. Facility Energy

**Power Usage Effectiveness ($\text{PUE}$)** is the ratio of total data-center facility energy (including cooling, power distribution losses, lighting, and UPS) to the energy consumed by the IT equipment itself ($\text{PUE} \ge 1.0$).

To prevent **double-counting facility overhead**, the calculator supports two explicit modes via `energy_scope`:

### Mode A — `energy_scope = "facility_included"`
Use this mode when the input `energy_kwh` **already includes** data-center facility overhead:

$$\text{Facility Energy (kWh)} = \text{Energy (kWh)}$$

$$\text{Carbon (kg CO}_2\text{e)} = \text{Energy (kWh)} \times \text{Carbon Intensity (kg CO}_2\text{e/kWh)}$$

- **Double-PUE Prevention**: If `energy_scope == "facility_included"` and a caller attempts to pass `pue > 1.0`, the validator raises a `CarbonCalculationError` so PUE is never applied twice.

### Mode B — `energy_scope = "it_only"` (Default)
Use this mode when the input `energy_kwh` represents **IT equipment consumption only** (such as server-level estimates from `optimization/energy/estimator.py`):

$$\text{Facility Energy (kWh)} = \text{IT Energy (kWh)} \times \text{PUE}$$

$$\text{Carbon (kg CO}_2\text{e)} = \text{Facility Energy (kWh)} \times \text{Carbon Intensity (kg CO}_2\text{e/kWh)}$$

---

## 5. Input Parameters and Units

| Parameter | Type | Unit | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `server_id` | `str` | — | Non-empty string | Unique server or resource identifier. |
| `energy_kwh` | `float \| int` | $\text{kWh}$ | $\ge 0$ | Input electrical energy consumption. |
| `carbon_intensity` | `float \| int` | $\text{kg CO}_2\text{e/kWh}$ | $\ge 0$ (or resolved via `region`) | Grid carbon intensity factor. |
| `region` | `str` | — | Non-empty string | Region or grid zone identifier. |
| `energy_scope` | `str` | — | `"it_only"` or `"facility_included"` | Boundary of the input `energy_kwh`. |
| `pue` *(optional)* | `float \| int` | ratio | $\ge 1.0$ (default: `1.0`) | Data-center Power Usage Effectiveness (applied only when `energy_scope == "it_only"`). |
| `data_source` *(optional)* | `str` | — | Non-empty string (default: `"simulated"`) | Origin of the energy input data. |

---

## 6. Output Format

```json
{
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
  "is_estimated": true
}
```

Every output distinguishes `energy_kwh` (input IT or facility energy) from `facility_energy_kwh` (PUE-adjusted facility energy), documents the applied `energy_scope` (`"it_only"` or `"facility_included"`), and sets `"is_estimated": true`.

---

## 7. Scientific & Accounting Assumptions and Limitations

1. **Estimated Operational Emissions Only (Scope 2 Proxy)**: This calculator estimates operational electricity emissions and does not include Scope 3 hardware embodied carbon (manufacturing, transport, end-of-life disposal).
2. **Static vs. Time-Varying Grid Intensity**: Grid carbon intensity fluctuates hourly and seasonally depending on renewable generation and fossil-fuel peaker dispatch. Using a static average factor provides an approximation rather than real-time marginal accounting.
3. **Not Verified Compliance Reporting**: Calculated values are model-based estimates (`"is_estimated": true`) for engineering decision-making and scenario comparison, not audited GHG Protocol compliance certificates.

---

## 8. Example Usage

```python
from optimization.carbon.calculator import calculate_carbon_emissions

payload = {
    "server_id": "server_001",
    "energy_kwh": 0.14,
    "carbon_intensity": 0.7,
    "region": "example_region",
    "energy_scope": "it_only",
    "pue": 1.5,
    "data_source": "simulated",
}

result = calculate_carbon_emissions(payload)
print(result)
```

### Standalone CLI Execution
```bash
python optimization/carbon/calculator.py
```

---

## 9. Testing Instructions

```bash
# Using Python's built-in unittest runner
python -m unittest optimization/carbon/test_carbon_calculator.py -v

# Or using pytest (when installed in active virtual environment)
python -m pytest optimization/carbon/test_carbon_calculator.py -v
```
