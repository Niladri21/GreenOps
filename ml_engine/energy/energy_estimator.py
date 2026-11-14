"""GreenOps ML Engine - Energy Estimator.

Calculates infrastructure power draw (Watts) and energy consumption (kWh),
strictly distinguishing measured hardware sensor metrics from empirical
model-based estimations with source tracking and confidence scoring.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from ml_engine.config.ml_config import HardwarePowerProfile


@dataclass
class PowerReading:
    """Represents a point-in-time infrastructure power reading."""

    power_watts: float
    is_measured: bool
    source: str
    confidence: float
    cpu_power_watts: float
    memory_power_watts: float
    disk_power_watts: float
    pue_overhead_watts: float
    timestamp: datetime = datetime.now(timezone.utc)

    def to_dict(self) -> Dict[str, Any]:
        """Convert reading to dictionary."""
        return {
            "power_watts": round(self.power_watts, 2),
            "is_measured": self.is_measured,
            "source": self.source,
            "confidence": round(self.confidence, 4),
            "breakdown": {
                "cpu_watts": round(self.cpu_power_watts, 2),
                "memory_watts": round(self.memory_power_watts, 2),
                "disk_watts": round(self.disk_power_watts, 2),
                "pue_overhead_watts": round(self.pue_overhead_watts, 2),
            },
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class EnergyConsumption:
    """Represents aggregated energy consumption over a duration."""

    total_kwh: float
    average_power_watts: float
    duration_hours: float
    is_measured: bool
    source: str
    confidence: float
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert energy consumption to dictionary."""
        return {
            "total_kwh": round(self.total_kwh, 4),
            "average_power_watts": round(self.average_power_watts, 2),
            "duration_hours": round(self.duration_hours, 4),
            "is_measured": self.is_measured,
            "source": self.source,
            "confidence": round(self.confidence, 4),
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
        }


class EnergyEstimator:
    """Calculates power draw and energy consumption from telemetry or hardware models."""

    def __init__(self, hardware_profile: Optional[HardwarePowerProfile] = None):
        """Initialize with an optional hardware power profile.

        If not provided, standard cloud/server defaults are applied.
        """
        self.profile = hardware_profile or HardwarePowerProfile()

    def estimate_power_from_telemetry(
        self,
        cpu_utilization_pct: float,
        ram_utilization_pct: Optional[float] = None,
        disk_active_pct: Optional[float] = None,
        direct_power_watts: Optional[float] = None,
        direct_energy_uj: Optional[float] = None,
        delta_seconds: Optional[float] = None,
    ) -> PowerReading:
        """Calculate power reading, preferring direct sensor measurements over estimation.

        Parameters
        ----------
        cpu_utilization_pct : float
            CPU utilization percentage (0.0 to 100.0).
        ram_utilization_pct : Optional[float]
            RAM utilization percentage (0.0 to 100.0).
        disk_active_pct : Optional[float]
            Disk activity percentage (0.0 to 100.0).
        direct_power_watts : Optional[float]
            Measured wattage from RAPL/IPMI or PSU sensor if available.
        direct_energy_uj : Optional[float]
            Microjoules counter delta from RAPL.
        delta_seconds : Optional[float]
            Time interval in seconds corresponding to energy_uj delta.
        """
        # Case 1: Direct wattage sensor measurement available
        if direct_power_watts is not None and direct_power_watts > 0:
            return PowerReading(
                power_watts=float(direct_power_watts),
                is_measured=True,
                source="sensor:direct_power_watts",
                confidence=1.0,
                cpu_power_watts=direct_power_watts * 0.7,
                memory_power_watts=direct_power_watts * 0.2,
                disk_power_watts=direct_power_watts * 0.1,
                pue_overhead_watts=0.0,
            )

        # Case 2: Energy microjoule counter delta available (e.g. RAPL energy_uj)
        if direct_energy_uj is not None and delta_seconds and delta_seconds > 0:
            # 1 Watt = 1 Joule / second = 1,000,000 uJ / second
            derived_watts = float(direct_energy_uj) / (delta_seconds * 1_000_000.0)
            if derived_watts > 0:
                return PowerReading(
                    power_watts=derived_watts,
                    is_measured=True,
                    source="rapl:energy_uj_delta",
                    confidence=0.98,
                    cpu_power_watts=derived_watts * 0.8,
                    memory_power_watts=derived_watts * 0.2,
                    disk_power_watts=0.0,
                    pue_overhead_watts=0.0,
                )

        # Case 3: Empirical hardware profile estimation
        cpu_pct = max(0.0, min(100.0, float(cpu_utilization_pct)))
        ram_pct = max(0.0, min(100.0, float(ram_utilization_pct or 0.0)))
        disk_pct = max(0.0, min(100.0, float(disk_active_pct or 0.0)))

        # CPU dynamic scaling: P_cpu = P_idle + (P_tdp - P_idle) * (u/100)
        # Using linear dynamic model with quadratic load adjustment
        load_ratio = cpu_pct / 100.0
        cpu_dynamic = (self.profile.tdp_watts - self.profile.idle_watts) * (
            0.8 * load_ratio + 0.2 * (load_ratio**2)
        )
        cpu_power = self.profile.idle_watts + cpu_dynamic

        # Memory power: DDR4/DDR5 base idle + dynamic usage
        mem_power = self.profile.ram_watts_per_gb * (ram_pct / 100.0) * 16.0  # Normalized to 16GB baseline

        # Disk power: Base drive wattage modulated by active time
        disk_power = self.profile.disk_watts_active * (disk_pct / 100.0)

        # Subtotal infrastructure power before PUE
        server_power = cpu_power + mem_power + disk_power

        # Total facility power including PUE datacenter cooling overhead
        pue = max(1.0, float(self.profile.pue))
        total_facility_power = server_power * pue
        pue_overhead = total_facility_power - server_power

        return PowerReading(
            power_watts=total_facility_power,
            is_measured=False,
            source="model:hardware_profile_estimation",
            confidence=0.85,
            cpu_power_watts=cpu_power,
            memory_power_watts=mem_power,
            disk_power_watts=disk_power,
            pue_overhead_watts=pue_overhead,
        )

    def calculate_energy(
        self,
        power_readings: List[PowerReading],
        duration_hours: Optional[float] = None,
    ) -> EnergyConsumption:
        """Calculate total energy consumption (kWh) over a series of power readings.

        Energy (kWh) = Average Power (W) * Duration (hours) / 1000
        """
        if not power_readings:
            return EnergyConsumption(
                total_kwh=0.0,
                average_power_watts=0.0,
                duration_hours=0.0,
                is_measured=False,
                source="empty_series",
                confidence=0.0,
            )

        powers = [r.power_watts for r in power_readings]
        avg_power = float(np.mean(powers))
        all_measured = all(r.is_measured for r in power_readings)
        any_measured = any(r.is_measured for r in power_readings)

        # Determine timestamps if available
        start_time = power_readings[0].timestamp
        end_time = power_readings[-1].timestamp

        if duration_hours is None:
            if len(power_readings) > 1 and start_time and end_time:
                delta_sec = (end_time - start_time).total_seconds()
                duration_hours = max(0.0001, delta_sec / 3600.0)
            else:
                # Default 1 sample = 1 minute = 1/60 hr
                duration_hours = len(power_readings) / 60.0

        # Energy formula: kWh = (Watts * hours) / 1000
        total_kwh = (avg_power * duration_hours) / 1000.0

        # Confidence blending
        confidences = [r.confidence for r in power_readings]
        mean_conf = float(np.mean(confidences))

        source_desc = (
            "sensor:all_measured"
            if all_measured
            else ("sensor:partially_measured" if any_measured else "model:estimated")
        )

        return EnergyConsumption(
            total_kwh=total_kwh,
            average_power_watts=avg_power,
            duration_hours=duration_hours,
            is_measured=all_measured,
            source=source_desc,
            confidence=mean_conf,
            start_time=start_time,
            end_time=end_time,
        )

    def estimate_dataframe(self, df: pd.DataFrame) -> List[PowerReading]:
        """Estimate power readings for every row in a telemetry DataFrame."""
        readings: List[PowerReading] = []
        if df.empty:
            return readings

        cpu_col = next((c for c in ["cpu_percent", "cpu_utilization", "cpu_usage"] if c in df.columns), None)
        ram_col = next((c for c in ["memory_percent", "memory_utilization", "ram_usage"] if c in df.columns), None)
        disk_col = next((c for c in ["disk_percent", "disk_utilization"] if c in df.columns), None)
        power_col = next((c for c in ["power_watts", "power_w", "system_power"] if c in df.columns), None)

        for _, row in df.iterrows():
            cpu_val = float(row[cpu_col]) if cpu_col and not pd.isna(row[cpu_col]) else 0.0
            ram_val = float(row[ram_col]) if ram_col and not pd.isna(row[ram_col]) else 0.0
            disk_val = float(row[disk_col]) if disk_col and not pd.isna(row[disk_col]) else 0.0
            direct_p = float(row[power_col]) if power_col and not pd.isna(row[power_col]) else None

            reading = self.estimate_power_from_telemetry(
                cpu_utilization_pct=cpu_val,
                ram_utilization_pct=ram_val,
                disk_active_pct=disk_val,
                direct_power_watts=direct_p,
            )
            readings.append(reading)

        return readings
