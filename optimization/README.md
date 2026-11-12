# GreenOps — Optimization and Sustainability Module (`optimization/`)

## 1. Module Architecture

The **Optimization & Sustainability Module** is an independent, deterministic, and FastAPI-compatible Python package that analyses hybrid-cloud and on-premises infrastructure telemetry to estimate energy consumption, calculate operational carbon emissions, generate explainable optimization recommendations, and simulate "what-if" optimization scenarios.

```text
optimization/
├── __init__.py                        # Unified package exports
├── AGENTS.md                          # Strict development rules & workspace boundaries
├── README.md                          # Architecture, methodology, and integration contracts
├── requirements.txt                   # Module dependencies
├── adapters/
│   ├── __init__.py
│   ├── cloud_adapter.py               # Normalizes cloud telemetry + ML insights
│   └── onprem_adapter.py              # Normalizes on-prem psutil telemetry + ML insights
├── config/
│   ├── __init__.py
│   └── defaults.py                    # Default PUE, duration, region, and profile settings
├── energy/
│   ├── __init__.py
│   ├── estimator.py                   # Single-server & fleet energy estimator
│   ├── hardware_profiles.py           # Configurable server hardware power profiles
│   ├── power_models.py                # Linear CPU-to-power & kWh mathematical models
│   ├── cloud_energy.py                # PUE overhead helper
│   ├── test_energy_estimator.py       # Energy unit tests
│   └── README.md                      # Energy methodology & limitations
├── carbon/
│   ├── __init__.py
│   ├── calculator.py                  # Single-server, fleet, and scenario comparison carbon engine
│   ├── emission_factors.py            # Mode A / Mode B PUE & kg/g CO2e formulas
│   ├── regional_factors.py            # Configurable regional grid carbon intensity registry
│   ├── test_carbon_calculator.py      # Carbon unit tests
│   └── README.md                      # Carbon accounting methodology
├── recommendations/
│   ├── __init__.py
│   ├── engine.py                      # Rule-based & ML-assisted recommendation engine
│   ├── underutilization.py            # Consistent CPU underutilization detector
│   ├── rightsizing.py                 # Defensible scenario savings integration
│   ├── scheduling.py                  # Sustained historical low-network analyzer
│   ├── consolidation.py               # Consolidation candidate summarizer
│   ├── test_recommendation_engine.py  # Recommendation engine unit tests
│   └── README.md                      # Recommendation rules & schemas
├── scenarios/
│   ├── __init__.py
│   ├── baseline.py                    # Baseline fleet state builder
│   ├── simulator.py                   # What-if scenario simulator (6 scenario types)
│   ├── comparison.py                  # Baseline vs. proposed delta calculator
│   └── README.md                      # Scenario simulation workflow & safety rules
├── schemas/
│   ├── __init__.py
│   ├── energy.py                      # Energy Pydantic schemas
│   ├── carbon.py                      # Carbon Pydantic schemas
│   ├── recommendation.py              # Recommendation Pydantic schemas
│   └── scenario.py                    # Scenario simulation Pydantic schemas
└── tests/
    ├── __init__.py
    ├── test_energy.py                 # Fleet & single-server energy test suite
    ├── test_carbon.py                 # Fleet, PUE & scenario carbon test suite
    ├── test_recommendations.py        # Recommendations & adapters test suite
    └── test_scenarios.py              # What-if scenario simulator test suite
```

---

## 2. Explicit Data Provenance Categories

GreenOps strictly separates four categories of data and never mixes them:

1. **Measured Telemetry (`data_source: "measured"`)**: Physical or OS-level resource utilization readings (CPU $\%$, RAM $\%$, Disk $\%$, Network $\text{Mbps}$) collected by `monitoring/`.
2. **Estimated Energy & Carbon Values (`is_estimated: true`)**: Model-derived power ($\text{W}$), energy ($\text{kWh}$), and operational emissions ($\text{kg CO}_2\text{e}$) computed from telemetry and hardware/grid assumptions. Never represented as physical power-meter readings.
3. **Simulated Optimization Projections (`is_simulated: true`, `data_category: "simulated_projection"`)**: Hypothetical "what-if" scenario comparisons produced by `optimization/scenarios/simulator.py`. Never claimed as guaranteed or realized savings.
4. **ML-Generated Predictions (`is_prediction: true`, `data_source: "ml_prediction"`)**: Forecasted utilization or anomaly scores supplied by `ml/`. Treated as supporting predictive evidence, never as current physical measurements.

---

## 3. Energy Estimation Methodology (`optimization/energy`)

- **Linear CPU Power Proxy**:
  $$P = P_{\text{idle}} + (P_{\text{max}} - P_{\text{idle}}) \times U, \quad U = \frac{\text{CPU Usage (\%)}}{100}$$
- **Electrical Energy ($\text{kWh}$)**:
  $$E = \frac{P \times \text{Duration (hours)}}{1000}$$
- Supports single servers (`estimate_energy`), multi-server fleets (`estimate_fleet_energy`), configurable `HardwarePowerProfile` presets (`edge_micro`, `standard_rack`, `compute_intensive`, `enterprise_high_density`), and safe fallback profiles (`fallback_server_type`) when hardware specs are missing.

---

## 4. Carbon Calculation Methodology (`optimization/carbon`)

- **Mode A (`energy_scope = "facility_included"`)**: Energy input already includes data-center overhead ($\text{Facility Energy} = \text{Energy}$). Passing $\text{PUE} > 1.0$ raises `CarbonCalculationError` to prevent double-counting.
- **Mode B (`energy_scope = "it_only"`)**: Energy input represents IT equipment only ($\text{Facility Energy} = \text{IT Energy} \times \text{PUE}$).
- **Emissions Formula**:
  $$\text{Carbon Emissions (kg CO}_2\text{e)} = \text{Facility Energy (kWh)} \times \text{Carbon Intensity (kg CO}_2\text{e/kWh)}$$
- Supports single resources (`calculate_carbon_emissions`), multi-resource fleets (`calculate_fleet_carbon_emissions`), and baseline-vs-optimized comparisons (`compare_carbon_scenarios`).

---

## 5. Recommendation Engine Workflow (`optimization/recommendations`)

Evaluates validated server telemetry and optional ML insights against 8 deterministic rules:
- `UNDERUTILIZED_SERVER` (CPU $< 10\%$, Priority: `Medium`)
- `HIGH_CPU_UTILIZATION` (CPU $> 90\%$, Priority: `High`)
- `HIGH_MEMORY_UTILIZATION` (Memory $> 85\%$, Priority: `High`)
- `HIGH_DISK_UTILIZATION` (Disk $> 85\%$, Priority: `Medium`)
- `LOW_NETWORK_ACTIVITY` (Combined network $< 1.0\text{ Mbps}$ across current + $\ge 3$ historical samples, Priority: `Low`)
- `ANOMALY_DETECTED` (ML `is_anomaly=True`, Priority: `High`)
- `PREDICTED_CAPACITY_PRESSURE` (ML predicted CPU $> 90\%$, Priority: `High`)
- `PREDICTED_MEMORY_PRESSURE` (ML predicted Memory $> 85\%$, Priority: `High`)

Every recommendation includes `recommendation_id` (UUID4), `category`, `priority`, `severity`, `risk_level`, `confidence`, `reason`, `description`, `evidence`, `suggested_action`, `expected_impact`, nullable `estimated_energy_saving_kwh` / `estimated_carbon_saving_kg`, and `approval_status = "pending_approval"`.

---

## 6. Scenario Simulator Workflow (`optimization/scenarios`)

`simulate_scenario()` evaluates 6 scenario types (`workload_consolidation`, `server_rightsizing`, `overprovisioned_reduction`, `cpu_utilization_optimization`, `memory_utilization_optimization`, `capacity_planning`):
1. Builds the validated baseline fleet state (`build_baseline_state`).
2. Computes the proposed fleet configuration while jointly enforcing CPU ($\le 75\%$), RAM ($\le 80\%$), Disk ($\le 80\%$), and HA floor ($\ge 2$ servers) constraints.
3. Computes energy, carbon, and optional electricity cost deltas (`compare_baseline_and_proposed`).
4. Flags any capacity or availability risks in `risks_and_warnings` and `is_safe_to_apply`.

---

## 7. Backend Integration Contract (Pending External Backend Implementation)

> **Status**: `PENDING EXTERNAL MODULE` (`backend/` currently contains README placeholders only).
> Because modifying `backend/` is outside the permitted workspace boundary, the required FastAPI integration contract is documented below for the Backend Engineer.

### Proposed FastAPI Endpoints to Mount in `backend/app/api/`

1. **`POST /api/v1/optimization/energy/estimate`**
   - **Handler**: `optimization.energy.estimate_energy` (single) or `optimization.energy.estimate_fleet_energy` (fleet).
   - **Request Body**: `EnergyEstimationInput` (`server_id`, `cpu_usage`, `idle_power_watts`, `max_power_watts`, `duration_hours`, `data_source`).
   - **Response Body**: `EnergyEstimationResult` / `FleetEnergyEstimationResult`.
2. **`POST /api/v1/optimization/carbon/calculate`**
   - **Handler**: `optimization.carbon.calculate_carbon_emissions` or `optimization.carbon.calculate_fleet_carbon_emissions`.
   - **Request Body**: `CarbonCalculationInput` (`server_id`, `energy_kwh`, `carbon_intensity`, `region`, `energy_scope`, `pue`, `data_source`).
   - **Response Body**: `CarbonCalculationResult` / `FleetCarbonCalculationResult`.
3. **`POST /api/v1/optimization/recommendations/generate`**
   - **Handler**: `optimization.recommendations.generate_recommendations`.
   - **Request Body**: Single server telemetry dict or `list[dict]` (normalized via `normalize_cloud_telemetry` / `normalize_onprem_telemetry`).
   - **Response Body**: `list[RecommendationOutput]`.
4. **`POST /api/v1/optimization/scenarios/simulate`**
   - **Handler**: `optimization.scenarios.simulate_scenario`.
   - **Request Body**: Scenario configuration dict (`scenario_type`, `servers` or `active_servers`, `cpu_usage`, `ram_usage`, `pue`, `carbon_intensity`, `proposed_changes`).
   - **Response Body**: `ScenarioSimulationResult`.

---

## 8. ML Integration Contract (Pending External ML Implementation)

> **Status**: `PENDING EXTERNAL MODULE` (`ml/` currently contains README placeholders only).
> The Recommendation Engine works with telemetry alone when ML outputs are omitted, and seamlessly accepts ML outputs when provided via the contract below:

```json
{
  "predicted_cpu_utilization": 93.5,
  "predicted_memory_utilization": 87.0,
  "workload_classification": "batch_compute",
  "anomaly_detection": {
    "is_anomaly": true,
    "metric": "cpu_usage",
    "score": 0.95,
    "details": "Sustained 3x deviation above rolling baseline."
  }
}
```

Pass this dictionary either directly inside the server payload or as `ml_insights` to `normalize_cloud_telemetry(raw_telemetry, ml_insights=...)` / `normalize_onprem_telemetry(raw_telemetry, ml_insights=...)`.

---

## 9. How to Run Tests

From the repository root (`c:\Nilu\VS Code\GreenOps\GreenOps`):

```bash
# Run the dedicated test suite in optimization/tests/
python -m unittest discover -s optimization/tests -p "test_*.py" -v

# Run all unit tests across the entire optimization/ directory
python -m unittest discover -s optimization -p "test_*.py" -v
```
