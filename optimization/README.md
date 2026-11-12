# GreenOps — Optimization and Sustainability Module

## Overview
The Optimization module analyzes infrastructure utilization and produces practical recommendations to reduce unnecessary resource consumption.

It also estimates energy consumption and associated carbon emissions, and allows users to compare infrastructure scenarios before approving optimization actions.

**Assigned Member:** Member 5 — Optimization and Sustainability Engineer

## Technology Stack
- Python
- Pandas
- NumPy
- Pydantic
- Scikit-learn (where required for supporting analysis)
- FastAPI-compatible interfaces

## Folder Structure
```text
optimization/
├── adapters/
│   ├── cloud_adapter.py
│   └── onprem_adapter.py
├── recommendations/
│   ├── engine.py
│   ├── rightsizing.py
│   ├── underutilization.py
│   ├── scheduling.py
│   └── consolidation.py
├── energy/
│   ├── estimator.py
│   ├── hardware_profiles.py
│   ├── cloud_energy.py
│   └── power_models.py
├── carbon/
│   ├── calculator.py
│   ├── emission_factors.py
│   └── regional_factors.py
├── scenarios/
│   ├── baseline.py
│   ├── simulator.py
│   └── comparison.py
├── schemas/
│   ├── recommendation.py
│   ├── energy.py
│   └── carbon.py
├── config/
├── tests/
├── requirements.txt
└── README.md
```

## Core Responsibilities

### 1. Resource Optimization
- Identify underutilized infrastructure resources.
- Recommend AWS instance rightsizing.
- Identify opportunities for on-premises workload consolidation.
- Recommend workload scheduling where appropriate.

### 2. Energy Estimation
- Estimate energy consumption using available power models.
- Support hardware-specific power profiles.
- Distinguish measured power from estimated power.
- Track energy consumption over time.

### 3. Carbon Emission Calculation
- Calculate associated CO2-equivalent emissions.
- Use appropriate regional electricity emission factors.
- Account for data-center PUE only when the energy input does not already include facility overhead.
- Record the source and version of emission factors.

### 4. Recommendation Engine
Generate actionable recommendations with:
- Recommendation ID
- Resource ID
- Category
- Description
- Priority
- Confidence
- Supporting evidence
- Estimated savings, when defensible
- Assumptions
- Approval status

### 5. Scenario Simulation
Compare baseline and proposed infrastructure configurations to estimate potential changes in:
- Resource utilization
- Energy consumption
- Carbon emissions
- Infrastructure cost, where reliable pricing data is available

## Energy and Carbon Calculation

When IT energy is known and facility overhead is not already included:

```text
Facility Energy = IT Energy × PUE
```

```text
CO2e = Facility Energy × Grid Carbon Intensity
```

If facility energy is already supplied, do not multiply by PUE again.

Use consistent units, such as kWh and kg CO2e.

## Optimization Workflow

```text
Backend Telemetry + ML Insights
              |
              v
       Utilization Analysis
              |
              v
    Underutilization Detection
              |
              v
     Optimization Strategies
              |
       +------+------+
       |             |
       v             v
  Energy Estimate  Cost Estimate
       |             |
       v             |
  Carbon Calculation|
       |             |
       +------+------+
              |
              v
       Scenario Simulation
              |
              v
   Recommendation Generation
              |
              v
       GreenOps Backend
              |
              v
     User Review and Approval
```

## Setup

```bash
cd optimization
python -m venv venv
```

Activate the environment and install dependencies:

```bash
pip install -r requirements.txt
```

Run tests:

```bash
python -m pytest tests/
```

## Development Guidelines
- Start with transparent rule-based optimization before adding complex ML-dependent logic.
- Use monitoring telemetry as the primary source of utilization evidence.
- Treat ML forecasts as supporting evidence, not absolute truth.
- Do not equate lower cloud cost with lower energy consumption.
- Do not claim physical energy savings from VM rightsizing without a defensible model.
- Clearly label estimated and measured energy values.
- Do not invent missing hardware power values or emission factors.
- Return null when savings cannot be reliably estimated.
- Every recommendation must include evidence, assumptions, and confidence.
- Recommendations must remain pending user approval; no automatic infrastructure changes in the MVP.

## Integration Dependencies
- Monitoring: provides utilization and infrastructure telemetry through the Backend.
- ML: provides forecasts and anomaly insights through the Backend.
- Backend: provides validated input data and stores optimization outputs.
- Frontend: displays recommendations, scenario comparisons, and sustainability analytics.

## Expected Outcome
An intelligent optimization and sustainability engine that helps GreenOps make infrastructure more efficient while providing transparent, evidence-based estimates of energy consumption and carbon emissions.
