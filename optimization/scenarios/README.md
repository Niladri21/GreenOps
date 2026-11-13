# GreenOps — Scenario Simulator (`optimization/scenarios`)

## 1. Purpose

The **Scenario Simulator** allows infrastructure operators to evaluate hypothetical ("what-if") optimization actions before approving or applying any changes. It reuses `optimization.energy` and `optimization.carbon` to project energy savings ($\text{kWh}$), carbon emission reductions ($\text{kg CO}_2\text{e}$), electricity cost savings, and post-optimization capacity risk.

---

## 2. Supported Scenarios

1. **`workload_consolidation`**: Consolidates workloads onto fewer active servers while enforcing configurable CPU, RAM, Disk, and high-availability (HA) floor constraints.
2. **`server_rightsizing`**: Evaluates migrating servers to a lower-power hardware profile (e.g., `standard_rack` $\rightarrow$ `edge_micro`) while scaling relative utilization by the target capacity ratio.
3. **`overprovisioned_reduction`**: Evaluates decommissioning a specified number of over-provisioned servers while verifying remaining capacity headroom.
4. **`cpu_utilization_optimization`**: Projects the energy and carbon impact of reducing CPU utilization (e.g., via algorithmic tuning or batch scheduling).
5. **`memory_utilization_optimization`**: Projects the impact of reducing RAM consumption, optionally chaining into workload consolidation when memory was the primary bottleneck.
6. **`capacity_planning`**: Models future workload growth ($\%$) alongside planned server additions to evaluate future headroom and sustainability impact.

---

## 3. Safety & Scientific Rules

- **Multi-Resource Constraints**: Never assumes a server can be decommissioned based on low CPU utilization alone. Consolidation jointly enforces `max_safe_cpu_percent` (default $75\%$), `max_safe_ram_percent` (default $80\%$), `max_safe_disk_percent` (default $80\%$), and `min_active_servers_for_ha` (default $2$).
- **Physical Capacity Protection**: Any scenario that pushes projected CPU, RAM, or Disk utilization above $100\%$ is rejected with a `ScenarioSimulationError`.
- **Simulated Projection Labeling**: All outputs include `"is_simulated": true` and `"data_category": "simulated_projection"`. Projected savings are never claimed as guaranteed physical savings.

---

## 4. Example Usage

```python
from optimization.scenarios import simulate_scenario

result = simulate_scenario(
    {
        "scenario_type": "workload_consolidation",
        "active_servers": 10,
        "cpu_usage": 15.0,
        "ram_usage": 30.0,
        "disk_usage": 25.0,
        "hardware_profile": "standard_rack",
        "duration_hours": 24.0,
        "pue": 1.4,
        "carbon_intensity": 0.45,
        "electricity_cost_per_kwh": 0.12,
    }
)
print(result["projected_savings"])
```

### Standalone CLI Execution
```bash
python optimization/scenarios/simulator.py
```

### Running Scenario Tests
```bash
python -m unittest optimization/tests/test_scenarios.py -v
```
