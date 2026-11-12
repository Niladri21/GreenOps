# GreenOps — Optimization Recommendation Engine (`optimization/recommendations`)

## 1. Purpose

The **Optimization Recommendation Engine** analyses server infrastructure utilization telemetry, historical time-series observations, ML anomaly detection results, and ML capacity forecasts to generate explainable, human-reviewed recommendations.

Every recommendation includes structured evidence, priority classification, suggested operator actions, and `approval_status = "pending_approval"`. The engine never modifies, resizes, or shuts down infrastructure automatically.

---

## 2. Architecture

```text
optimization/recommendations/
├── __init__.py                    # Public package interface
├── engine.py                      # Core validation, rule evaluation, and RecommendationEngine
├── underutilization.py            # Rule A: Consistent CPU underutilization check
├── rightsizing.py                 # Scenario-based energy/carbon savings integration
├── scheduling.py                  # Rule E: Sustained historical low network activity check
├── consolidation.py               # Consolidation candidate aggregation helper
├── test_recommendation_engine.py  # Comprehensive unit test suite
└── README.md                      # Documentation
```

The engine integrates with:
- `optimization.energy.estimator.estimate_energy` (Step 2)
- `optimization.carbon.calculator.calculate_carbon_emissions` (Step 3)

---

## 3. Input Schema

Each server dictionary passed to `generate_recommendations()` or `RecommendationEngine.evaluate()` accepts:

| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `server_id` | `str` | Yes | Non-empty string | Unique server identifier. |
| `cpu_usage` | `float \| int` | Yes | $0 \le x \le 100$ | Current CPU utilization ($\%$). |
| `memory_usage` | `float \| int` | Yes | $0 \le x \le 100$ | Current RAM utilization ($\%$). |
| `disk_usage` | `float \| int` | Yes | $0 \le x \le 100$ | Current disk storage utilization ($\%$). |
| `network_upload_mbps` | `float \| int` | Yes | $\ge 0$ | Current network upload throughput ($\text{Mbps}$). |
| `network_download_mbps` | `float \| int` | Yes | $\ge 0$ | Current network download throughput ($\text{Mbps}$). |
| `historical_metrics` | `list[dict]` | No | Valid metric dicts | Historical observations for sustained trend verification. |
| `anomaly_detection` | `dict \| bool` | No | `is_anomaly`, `metric`, `score`, `details` | ML anomaly detection output. |
| `predicted_cpu_utilization` | `float \| int` | No | $0 \le x \le 100$ | ML-forecasted CPU utilization ($\%$). |
| `data_source` | `str` | No | Default: `"measured"` | Provenance (`"measured"`, `"estimated"`, `"simulated"`). |

Optional scenario parameters for defensible rightsizing estimates:
- `idle_power_watts`, `max_power_watts`, `target_idle_power_watts`, `target_max_power_watts`, `duration_hours`, `carbon_intensity`, `region`, `energy_scope`, `pue`.

---

## 4. Output Schema

Each recommendation dictionary contains:

```json
{
  "recommendation_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
  "server_id": "server_underutilized_01",
  "recommendation_type": "UNDERUTILIZED_SERVER",
  "title": "Underutilized Server — Review Rightsizing",
  "description": "Server 'server_underutilized_01' has CPU utilization consistently below 10.0% (observed: 6.5%). Review server rightsizing to a smaller instance or capacity tier after human verification.",
  "priority": "Medium",
  "evidence": {
    "metric": "cpu_usage",
    "current_cpu_usage_percent": 6.5,
    "observed_average_cpu_percent": 6.5,
    "threshold_percent": 10.0,
    "historical_samples_evaluated": 0,
    "measurement_type": "observed_telemetry"
  },
  "suggested_action": "Review server rightsizing options and approve migration to a lower-capacity hardware profile or instance size if peak workload requirements permit.",
  "estimated_energy_saving_kwh": null,
  "estimated_carbon_saving_kg": null,
  "approval_status": "pending_approval",
  "created_at": "2026-11-05T07:38:00+00:00",
  "data_source": "measured"
}
```

---

## 5. Recommendation Rules & Priority Levels

| Rule | Type Constant | Trigger Condition (Default) | Priority | Suggested Action |
| :--- | :--- | :--- | :--- | :--- |
| **A** | `UNDERUTILIZED_SERVER` | CPU utilization consistently $< 10\%$ | **Medium** | Review server rightsizing. |
| **B** | `HIGH_CPU_UTILIZATION` | CPU utilization consistently $> 90\%$ | **High** | Investigate compute capacity & saturation. |
| **C** | `HIGH_MEMORY_UTILIZATION` | Memory utilization consistently $> 85\%$ | **High** | Optimize memory footprint or capacity. |
| **D** | `HIGH_DISK_UTILIZATION` | Disk utilization $> 85\%$ | **Medium** | Storage cleanup and lifecycle optimization. |
| **E** | `LOW_NETWORK_ACTIVITY` | Combined network $< 1.0\text{ Mbps}$ across current + $\ge 3$ historical samples | **Low** | Investigate workload scheduling or consolidation (does not assume server is unnecessary). |
| **F** | `ANOMALY_DETECTED` | ML anomaly detection reports `is_anomaly=True` | **High** | Investigate anomalous metric and workload changes. |
| **G** | `PREDICTED_CAPACITY_PRESSURE` | ML predicted CPU utilization $> 90\%$ | **High** | Proactive capacity planning (clearly labeled as forecast, not current measurement). |

---

## 6. Configuration

Thresholds can be customized via `RecommendationThresholds`:

```python
from optimization.recommendations import RecommendationEngine, RecommendationThresholds

custom_thresholds = RecommendationThresholds(
    underutilized_cpu_threshold=15.0,
    high_cpu_threshold=85.0,
    high_memory_threshold=80.0,
    high_disk_threshold=80.0,
    low_network_mbps_threshold=2.0,
    min_historical_network_samples=5,
    predicted_cpu_threshold=88.0,
)
engine = RecommendationEngine(thresholds=custom_thresholds)
```

---

## 7. Usage Examples

```python
from optimization.recommendations import generate_recommendations

recs = generate_recommendations(
    {
        "server_id": "srv_web_01",
        "cpu_usage": 6.2,
        "memory_usage": 40.0,
        "disk_usage": 50.0,
        "network_upload_mbps": 15.0,
        "network_download_mbps": 30.0,
        "data_source": "measured",
    }
)
```

### Standalone CLI Execution
```bash
python -m optimization.recommendations.engine
```

---

## 8. Testing Instructions

```bash
# Run recommendations unit tests
python -m unittest optimization/recommendations/test_recommendation_engine.py -v

# Run all optimization tests across energy, carbon, and recommendations
python -m unittest discover -s optimization -p "test_*.py" -v
```

---

## 9. Limitations & Safety Guarantees

1. **No Invented Savings**: `estimated_energy_saving_kwh` and `estimated_carbon_saving_kg` default to `None` (`null`) unless explicit baseline and target hardware power profiles are supplied for a scenario comparison.
2. **Human-in-the-Loop**: All recommendations are created with `approval_status = "pending_approval"`. No automated infrastructure actions are executed.
3. **Low Network Caveat**: Sustained low network throughput does not prove a server is idle (e.g., offline compute jobs or warm standby nodes); Rule E requires historical confirmation and explicitly documents this caveat in `evidence`.
4. **Predictions vs. Measurements**: Rule G (`PREDICTED_CAPACITY_PRESSURE`) explicitly records `is_prediction: True` and `measurement_type: "ml_forecast_not_current_measurement"`.
