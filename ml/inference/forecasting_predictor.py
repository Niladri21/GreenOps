"""Reusable CPU & RAM Forecasting Inference Engine for GreenOps Phase 3.

Loads the persisted Random Forest CPU and RAM models plus metadata via Joblib,
validates recent historical observations without ever training during inference,
computes strictly backward-looking features in the exact training feature order,
and returns clearly separated measured-latest vs predicted-15m values.
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from typing import Any, Dict, Literal, Optional

import pandas as pd

from ml.models.forecasting.random_forest_forecaster import (
    HORIZON_SECONDS,
    ForecastingFeatureBuilder,
    ResourceRandomForestForecaster,
)
from ml.schemas.forecasting import ResourceForecastPrediction


DEFAULT_CPU_MODEL_PATH = r"ml\artifacts\forecasting\cpu_forecaster.joblib"
DEFAULT_RAM_MODEL_PATH = r"ml\artifacts\forecasting\ram_forecaster.joblib"
DEFAULT_METADATA_PATH = r"ml\artifacts\forecasting\forecasting_metadata.json"
PERSISTENCE_RAM_MODEL_VERSION = "persistence-baseline-v1.0.0"
RAMStrategy = Literal["persistence", "random_forest"]
VALID_RAM_STRATEGIES = ("persistence", "random_forest")


class ResourceForecaster:
    """High-level inference interface for 15-minute-ahead CPU & RAM prediction."""

    def __init__(
        self,
        cpu_model_path: str = DEFAULT_CPU_MODEL_PATH,
        ram_model_path: str = DEFAULT_RAM_MODEL_PATH,
        metadata_path: str = DEFAULT_METADATA_PATH,
        ram_strategy: RAMStrategy = "persistence",
    ):
        if ram_strategy not in VALID_RAM_STRATEGIES:
            raise ValueError(
                f"Invalid ram_strategy '{ram_strategy}'. Expected one of {VALID_RAM_STRATEGIES}."
            )
        self.cpu_model_path = cpu_model_path
        self.ram_model_path = ram_model_path
        self.metadata_path = metadata_path
        self.ram_strategy: RAMStrategy = ram_strategy

        self._cpu_model: Optional[ResourceRandomForestForecaster] = None
        self._ram_model: Optional[ResourceRandomForestForecaster] = None
        self._metadata: Optional[Dict[str, Any]] = None
        self._feature_builder = ForecastingFeatureBuilder()

    @property
    def cpu_model(self) -> ResourceRandomForestForecaster:
        if self._cpu_model is None:
            self._cpu_model = ResourceRandomForestForecaster.load(self.cpu_model_path)
        return self._cpu_model

    @property
    def ram_model(self) -> ResourceRandomForestForecaster:
        if self._ram_model is None:
            self._ram_model = ResourceRandomForestForecaster.load(self.ram_model_path)
        return self._ram_model

    @property
    def metadata(self) -> Optional[Dict[str, Any]]:
        if self._metadata is None and os.path.exists(self.metadata_path):
            with open(self.metadata_path, "r", encoding="utf-8") as f:
                self._metadata = json.load(f)
        return self._metadata

    def forecast(
        self,
        history_df: pd.DataFrame,
        ram_strategy: Optional[RAMStrategy] = None,
    ) -> Dict[str, Any]:
        """Generate a 15-minute-ahead CPU & RAM forecast from recent history.

        Args:
            history_df: Chronological observations containing at least columns
                        [timestamp, cpu_utilization_pct, mem_used_gib] spanning at
                        least 5 minutes (300s) for causal lag warmup (10+ minutes
                        recommended for full 600s rolling windows).
            ram_strategy: Optional override ("persistence" or "random_forest").
                          Defaults to instance `ram_strategy` ("persistence").

        Returns:
            Dictionary validating against ResourceForecastPrediction where measured
            baseline values and predicted 15m values are explicitly separated.
        """
        strategy = ram_strategy if ram_strategy is not None else self.ram_strategy
        if strategy not in VALID_RAM_STRATEGIES:
            raise ValueError(
                f"Invalid ram_strategy '{strategy}'. Expected one of {VALID_RAM_STRATEGIES}."
            )

        feat_df, run_meta = self._feature_builder.transform_single_run(
            history_df, include_targets=False, validate_horizon=True
        )
        if feat_df.empty:
            raise ValueError(
                "Insufficient historical span for causal lags (at least 300s of prior samples required)."
            )
        if run_meta.get("has_stale_tail"):
            raise ValueError(
                f"Latest input telemetry at {run_meta['latest_input_timestamp']} is unusable due to a trailing temporal gap "
                f"or insufficient continuous post-gap history; latest usable observation was {run_meta['latest_usable_timestamp']}."
            )

        # Ensure inference feature list matches persisted CPU model artifact
        expected_cpu_cols = list(self.cpu_model.feature_names)

        latest_row = feat_df.iloc[[-1]].copy()
        latest_ts = pd.Timestamp(latest_row["timestamp"].iloc[0]).to_pydatetime()
        target_ts = (pd.Timestamp(latest_ts) + timedelta(seconds=HORIZON_SECONDS)).to_pydatetime()

        latest_cpu = float(latest_row["cpu_utilization_pct"].iloc[0])
        latest_ram = float(latest_row["mem_used_gib"].iloc[0])

        pred_cpu = float(self.cpu_model.predict(latest_row[expected_cpu_cols])[0])

        if strategy == "persistence":
            pred_ram = max(latest_ram, 0.0)
            ram_model_version = PERSISTENCE_RAM_MODEL_VERSION
        else:
            expected_ram_cols = list(self.ram_model.feature_names)
            if expected_cpu_cols != expected_ram_cols:
                raise RuntimeError("CPU and RAM model feature_names mismatch.")
            pred_ram = float(self.ram_model.predict(latest_row[expected_ram_cols])[0])
            ram_model_version = self.ram_model.model_version

        payload = ResourceForecastPrediction(
            forecast_generated_from_timestamp=latest_ts,
            forecast_target_timestamp=target_ts,
            horizon_minutes=15,
            horizon_steps=int(run_meta["horizon_steps"]),
            sampling_interval_sec=float(run_meta["sampling_interval_sec"]),
            latest_measured_cpu_pct=round(latest_cpu, 4),
            latest_measured_ram_gib=round(latest_ram, 4),
            predicted_cpu_utilization_pct=round(pred_cpu, 4),
            predicted_ram_used_gib=round(pred_ram, 4),
            cpu_delta_pct=round(pred_cpu - latest_cpu, 4),
            ram_delta_gib=round(pred_ram - latest_ram, 4),
            cpu_model_version=self.cpu_model.model_version,
            ram_model_version=ram_model_version,
        )
        return payload.model_dump()

