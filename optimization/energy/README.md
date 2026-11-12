# GreenOps — Energy Estimation Engine (`optimization/energy`)

## 1. Purpose of the Module

The **Energy Estimation Engine** estimates server electrical power consumption (in watts) and electrical energy usage (in kilowatt-hours, $\text{kWh}$) from CPU utilization telemetry and configurable hardware power assumptions.

It is designed as an independent, deterministic, and FastAPI-compatible component within the GreenOps Optimization and Sustainability module (`optimization/energy/`).

---

## 2. Calculation Methodology & Formula Explanation

### Linear CPU Power Estimation Model

Server power draw is estimated using a linear interpolation between the server's idle power and maximum (full-load) power based on average CPU utilization:

$$P = P_{\text{idle}} + (P_{\text{max}} - P_{\text{idle}}) \times U$$

Where:
- $P$: Estimated average server power consumption in **watts ($\text{W}$)**.
- $P_{\text{idle}}$: Idle power consumption in **watts ($\text{W}$)** at $0\%$ CPU utilization.
- $P_{\text{max}}$: Maximum power consumption in **watts ($\text{W}$)** at $100\%$ CPU utilization.
- $U$: CPU utilization expressed as a fraction between $0$ and $1$:
  $$U = \frac{\text{CPU Usage (\%)}}{100}$$

### Electrical Energy Consumption ($\text{kWh}$)

Total electrical energy consumed over a measurement window is computed as:

$$E = \frac{P \times \text{Duration (hours)}}{1000}$$

Where:
- $E$: Estimated electrical energy consumption in **kilowatt-hours ($\text{kWh}$)**.
- $\text{Duration (hours)}$: Length of the observation window in hours ($> 0$).
- $1000$: Conversion factor from watt-hours ($\text{Wh}$) to kilowatt-hours ($\text{kWh}$).

---

## 3. Input Parameters and Units

| Parameter | Type | Unit | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `server_id` | `str` | — | Non-empty string | Unique identifier of the target server. |
| `cpu_usage` | `float \| int` | `%` | $0 \le \text{cpu\_usage} \le 100$ | Average CPU utilization percentage. |
| `idle_power_watts` | `float \| int` | $\text{W}$ | $\ge 0$ (or supplied via `server_type`) | Power consumption when the server is idle ($0\%$ CPU). |
| `max_power_watts` | `float \| int` | $\text{W}$ | $\ge \text{idle\_power\_watts}$ | Power consumption at full load ($100\%$ CPU). |
| `duration_hours` | `float \| int` | $\text{hours}$ | $> 0$ | Measurement duration in hours. |
| `server_type` *(optional)* | `str` | — | Registered profile name | Optional hardware profile (`edge_micro`, `standard_rack`, `compute_intensive`, `enterprise_high_density`). |
| `data_source` *(optional)* | `str` | — | Non-empty string (default: `"simulated"`) | Source descriptor for the input metrics. |

All numeric inputs are strictly validated against `None`, non-numeric types, booleans, `NaN`, and `±Infinity`.

---

## 4. Output Format

The estimator returns a structured JSON-compatible dictionary (or `EnergyEstimationResult` Pydantic model):

```json
{
  "server_id": "server_001",
  "cpu_usage": 45.5,
  "estimated_power_watts": 134.6,
  "energy_kwh": 0.1346,
  "duration_hours": 1,
  "calculation_method": "linear_cpu_power_estimation",
  "data_source": "simulated",
  "is_estimated": true
}
```

### Output Fields
- `server_id` (`str`): Server identifier.
- `cpu_usage` (`float`): Validated CPU utilization ($\%$).
- `estimated_power_watts` (`float`): Estimated average power draw ($\text{W}$).
- `energy_kwh` (`float`): Estimated energy consumption ($\text{kWh}$).
- `duration_hours` (`int | float`): Measurement window in hours.
- `calculation_method` (`str`): Always `"linear_cpu_power_estimation"` for this model.
- `data_source` (`str`): Origin of input telemetry (e.g., `"simulated"`).
- `is_estimated` (`bool`): Always `true` to ensure estimated values are never confused with physical power meter readings.

---

## 5. Important Scientific Limitations & Assumptions

> **CRITICAL SCIENTIFIC LIMITATION**:
> CPU utilization is only a proxy for server power consumption. The linear model (`P = P_idle + (P_max - P_idle) * U`) is a simplified estimation approach, **not** a substitute for physical power measurements (such as Intel RAPL, smart PDUs, or BMC/IPMI power telemetry).

Key assumptions and limitations:
1. **CPU-Centric Proxy**: Memory (DRAM), storage I/O (NVMe/SSD/HDD), network interface cards (NICs), GPUs/accelerators, and cooling fan curves also consume significant power that does not always scale linearly with CPU utilization.
2. **Non-Linear Hardware Behavior**: Modern processors employ Dynamic Voltage and Frequency Scaling (DVFS), Turbo Boost, and deep C-states, which create non-linear power-to-utilization curves in real hardware.
3. **Thermal & Ambient Effects**: Static power leakage increases with ambient temperature and component aging, which is not captured by a static `(P_idle, P_max)` pair.
4. **IT vs. Facility Boundary**: The base estimator calculates server-level IT power/energy. Data-center facility overhead (PUE) should only be applied downstream (e.g., via `apply_pue_overhead` in `cloud_energy.py`) when facility overhead is not already included.

Because of these factors, all outputs set `"is_estimated": true` and `"calculation_method": "linear_cpu_power_estimation"`. Never report these values as metered electricity usage.

---

## 6. Example Usage

### Direct Dictionary Input
```python
from optimization.energy.estimator import estimate_energy

payload = {
    "server_id": "server_001",
    "cpu_usage": 45.5,
    "idle_power_watts": 80,
    "max_power_watts": 200,
    "duration_hours": 1,
}

result = estimate_energy(payload)
print(result)
```

### Using Configurable Server Profiles (`EnergyEstimator`)
```python
from optimization.energy.estimator import EnergyEstimator
from optimization.energy.hardware_profiles import HardwarePowerProfile

estimator = EnergyEstimator()

# Estimate using a built-in server profile ("compute_intensive": 120W idle, 350W max)
res = estimator.estimate(
    server_id="compute_node_04",
    cpu_usage=60.0,
    duration_hours=2.0,
    server_type="compute_intensive",
)

# Register a custom server profile
estimator.register_profile(
    HardwarePowerProfile(
        profile_name="storage_heavy",
        idle_power_watts=110.0,
        max_power_watts=240.0,
        description="High-density storage server",
    )
)
```

### Standalone CLI Execution
```bash
python optimization/energy/estimator.py
```

---

## 7. Testing Instructions

Run the test suite from the repository root or `optimization/` directory:

```bash
# Using pytest (when installed in active virtual environment)
python -m pytest optimization/energy/test_energy_estimator.py -v

# Or using Python's built-in unittest runner (zero external test runner required)
python -m unittest optimization/energy/test_energy_estimator.py -v
```
