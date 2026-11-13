"""GreenOps Sustainability Carbon and Power Consumption Estimator Processor.

Computes instantaneous operational power draw (Watts), interval energy usage (kWh),
and greenhouse gas carbon emissions (gCO2e) based on host utilization, processor
core topology, regional electrical grid carbon intensity factors, and datacenter PUE.

Mathematical Model:
    1. Linear Power Draw (SPECpower/Cloud Carbon Footprint standard):
       P(t) = (P_idle + (P_max - P_idle) * (CPU_util / 100)) * Cores
    2. Operational Energy:
       E(kWh) = (P(t) * Delta_t_seconds) / 3,600,000
    3. Operational Carbon Footprint:
       Emissions(gCO2e) = E(kWh) * PUE * GridCarbonIntensity(gCO2e/kWh)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Union

from monitoring.formatters.telemetry import (
    MetricQuality,
    MetricQualityStatus,
    NormalizedMetric,
    NormalizedTelemetry,
    SystemTelemetryPayload,
)
from monitoring.processors.base import BaseProcessor

logger = logging.getLogger("greenops.monitoring.processors.carbon_estimator")

# Regional Grid Carbon Intensity Factors in gCO2e per kWh (Source: Ember / Cloud Carbon Footprint)
DEFAULT_GRID_CARBON_INTENSITY: Dict[str, float] = {
    # AWS Regions
    "ap-south-1": 708.0,      # Mumbai, India
    "ap-south-2": 708.0,      # Hyderabad, India
    "us-east-1": 379.0,       # N. Virginia, USA
    "us-east-2": 444.0,       # Ohio, USA
    "us-west-1": 138.0,       # N. California, USA
    "us-west-2": 195.0,       # Oregon, USA (hydro/wind)
    "eu-west-1": 316.0,       # Ireland
    "eu-central-1": 338.0,    # Frankfurt, Germany
    "eu-west-3": 56.0,        # Paris, France (nuclear low-carbon)
    "ap-southeast-1": 408.0,  # Singapore
    # On-Premises Global Baseline
    "on_prem": 475.0,         # Global average grid factor
    "default": 475.0,
}


class CarbonEstimatorProcessor(BaseProcessor):
    """Enriches telemetry records with estimated power draw and carbon emissions."""

    def __init__(
        self,
        idle_watts_per_core: float = 3.5,
        max_watts_per_core: float = 18.0,
        cloud_pue: float = 1.15,
        on_prem_pue: float = 1.50,
        custom_grid_intensity: Optional[Dict[str, float]] = None,
        enabled: bool = True,
    ) -> None:
        """Initialize the carbon estimator processor.

        Args:
            idle_watts_per_core: Baseline idle power consumption per logical core (Watts).
            max_watts_per_core: Peak 100% load power consumption per logical core (Watts).
            cloud_pue: Power Usage Effectiveness for cloud datacenters (default 1.15).
            on_prem_pue: Power Usage Effectiveness for on-prem datacenters (default 1.50).
            custom_grid_intensity: Optional override mapping of region to gCO2e/kWh.
            enabled: Whether this processor stage is active.
        """
        super().__init__(name="CarbonEstimatorProcessor", enabled=enabled)
        self.idle_watts_per_core: float = idle_watts_per_core
        self.max_watts_per_core: float = max_watts_per_core
        self.cloud_pue: float = cloud_pue
        self.on_prem_pue: float = on_prem_pue
        self.grid_intensity: Dict[str, float] = {
            **DEFAULT_GRID_CARBON_INTENSITY,
            **(custom_grid_intensity or {}),
        }

    def _resolve_grid_factor(self, region: Optional[str], source: Optional[str]) -> float:
        """Resolve regional carbon intensity factor in gCO2e per kWh."""
        if region and region.lower() in self.grid_intensity:
            return self.grid_intensity[region.lower()]
        if source and source.lower() == "on_prem":
            return self.grid_intensity.get("on_prem", 475.0)
        return self.grid_intensity.get("default", 475.0)

    def _resolve_pue(self, source: Optional[str]) -> float:
        """Resolve datacenter PUE based on infrastructure tier."""
        if source and source.lower() in ("cloud", "aws", "azure", "gcp"):
            return self.cloud_pue
        return self.on_prem_pue

    def compute_metrics(
        self,
        cpu_util_percent: Optional[float],
        cores: int,
        interval_seconds: int,
        region: Optional[str] = None,
        source: Optional[str] = None,
    ) -> Dict[str, Optional[float]]:
        """Compute estimated Watts, kWh, and gCO2e for an observation window."""
        if cpu_util_percent is None or cpu_util_percent < 0.0:
            return {
                "power_watts": None,
                "energy_kwh": None,
                "carbon_emissions_grams": None,
            }

        safe_cores = max(1, cores)
        bounded_cpu = max(0.0, min(100.0, float(cpu_util_percent)))

        # Power draw per core
        core_power = self.idle_watts_per_core + (
            (self.max_watts_per_core - self.idle_watts_per_core) * (bounded_cpu / 100.0)
        )
        total_watts = core_power * safe_cores

        # Energy consumption in kWh over the interval
        safe_interval = max(1, interval_seconds)
        energy_kwh = (total_watts * safe_interval) / 3_600_000.0

        # Carbon footprint in gCO2e
        pue = self._resolve_pue(source)
        grid_factor = self._resolve_grid_factor(region, source)
        carbon_g = energy_kwh * pue * grid_factor

        return {
            "power_watts": round(total_watts, 3),
            "energy_kwh": round(energy_kwh, 6),
            "carbon_emissions_grams": round(carbon_g, 4),
        }

    def process(
        self,
        telemetry: Union[NormalizedTelemetry, SystemTelemetryPayload],
    ) -> Union[NormalizedTelemetry, SystemTelemetryPayload]:
        """Enrich telemetry record with power and carbon footprint estimates."""
        if not self.enabled:
            return telemetry

        if isinstance(telemetry, NormalizedTelemetry):
            return self._process_normalized(telemetry)
        elif isinstance(telemetry, SystemTelemetryPayload):
            return self._process_system_payload(telemetry)

        return telemetry

    def _process_normalized(self, normalized: NormalizedTelemetry) -> NormalizedTelemetry:
        """Enrich a NormalizedTelemetry container with canonical sustainability metrics."""
        cpu_val = normalized.get_metric_value("cpu_utilization_percent")
        cores_val = normalized.get_metric_value("cpu_logical_cores")
        cores = int(cores_val) if cores_val is not None else 2

        estimates = self.compute_metrics(
            cpu_util_percent=cpu_val,
            cores=cores,
            interval_seconds=normalized.collection_interval_seconds,
            region=normalized.resource.region,
            source=normalized.resource.source,
        )

        now = normalized.collected_at or datetime.now(timezone.utc)
        new_metrics = list(normalized.metrics)

        def make_metric(name: str, val: Optional[float], unit: str) -> NormalizedMetric:
            status = MetricQualityStatus.ESTIMATED if val is not None else MetricQualityStatus.MISSING
            flags = ["carbon_estimated"] if val is not None else ["missing_value"]
            return NormalizedMetric(
                metric_name=name,
                value=val,
                unit=unit,
                observed_at=now,
                quality=MetricQuality(
                    status=status,
                    reason="Estimated via SPECpower linear CPU load model and regional PUE/grid factors.",
                    quality_flags=flags,
                ),
            )

        new_metrics.append(make_metric("power_consumption_watts", estimates["power_watts"], "watts"))
        new_metrics.append(make_metric("energy_consumption_kwh", estimates["energy_kwh"], "kilowatt_hours"))
        new_metrics.append(make_metric("carbon_emissions_grams", estimates["carbon_emissions_grams"], "grams_co2e"))

        return NormalizedTelemetry(
            schema_version=normalized.schema_version,
            sample_id=normalized.sample_id,
            resource=normalized.resource,
            collected_at=normalized.collected_at,
            collection_interval_seconds=normalized.collection_interval_seconds,
            metrics=new_metrics,
        )

    def _process_system_payload(self, payload: SystemTelemetryPayload) -> SystemTelemetryPayload:
        """For legacy SystemTelemetryPayload, calculation runs without modifying fixed schemas."""
        # Payload remains structurally backward-compatible while logger notes sustainability estimates
        if payload.cpu:
            cores = payload.cpu.logical_cores or 2
            estimates = self.compute_metrics(
                cpu_util_percent=payload.cpu.usage_percent,
                cores=cores,
                interval_seconds=payload.collection_interval_seconds,
                source=payload.source,
            )
            self.logger.debug(
                "Telemetry record server_id=%s sustainability estimates: Watts=%s, Carbon=%s gCO2e",
                payload.server_id,
                estimates["power_watts"],
                estimates["carbon_emissions_grams"],
            )
        return payload

