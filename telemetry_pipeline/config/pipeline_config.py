"""Configuration schemas and defaults for the GreenOps Telemetry Normalization & ML Preprocessing Pipeline.

Defines Pydantic v2 settings for:
1. Ingestion limits and batch buffering.
2. Telemetry normalization rules and metric schemas.
3. Data quality checks and impossible value ranges.
4. Missing data imputation strategies with leak-free chronological limits.
5. Outlier detection methods (IQR, Z-score, rolling statistics).
6. Time-series aggregation and rate-safe windowing.
7. Feature engineering parameters (rolling windows, lags, volatility, trends).
8. ML dataset preparation (scaling, chronological train/validation/test splits).
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ImputationStrategy(str, Enum):
    """Supported missing value imputation strategies."""

    FORWARD_FILL = "forward_fill"
    BACKWARD_FILL = "backward_fill"
    MEAN = "mean"
    MEDIAN = "median"
    INTERPOLATE = "interpolate"
    MASK = "mask"
    DROP = "drop"


class OutlierMethod(str, Enum):
    """Supported statistical outlier detection algorithms."""

    IQR = "iqr"
    ZSCORE = "zscore"
    ROLLING = "rolling"
    THRESHOLDS = "thresholds"


class ScalerType(str, Enum):
    """Supported feature scaling algorithms."""

    STANDARD = "standard"
    MINMAX = "minmax"
    ROBUST = "robust"


class SplitStrategy(str, Enum):
    """Supported dataset splitting strategies."""

    CHRONOLOGICAL = "chronological"
    GROUP_CHRONOLOGICAL = "group_chronological"


class DataQualityThresholds(BaseModel):
    """Acceptable physical ranges for incoming infrastructure metrics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cpu_min_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    cpu_max_percent: float = Field(default=100.0, ge=0.0, le=100.0)
    memory_min_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    memory_max_percent: float = Field(default=100.0, ge=0.0, le=100.0)
    disk_min_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    disk_max_percent: float = Field(default=100.0, ge=0.0, le=100.0)
    max_network_throughput_bps: float = Field(
        default=100_000_000_000.0,  # 100 Gbps sanity ceiling
        ge=0.0,
        description="Physical ceiling for network throughput in bytes/sec.",
    )
    max_sampling_gap_seconds: float = Field(
        default=3600.0,  # 1 hour gap considered an outage
        gt=0.0,
        description="Max gap duration before interpolation/ffill is halted.",
    )


class MissingDataConfig(BaseModel):
    """Configuration for handling missing telemetry values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    default_strategy: ImputationStrategy = Field(
        default=ImputationStrategy.FORWARD_FILL,
        description="Default missing-data imputation strategy.",
    )
    max_stale_steps: int = Field(
        default=3,
        ge=1,
        le=50,
        description="Max consecutive missing steps allowed for forward-fill.",
    )
    max_outage_seconds: float = Field(
        default=300.0,
        gt=0.0,
        description="Maximum seconds of missing telemetry before ffill stops.",
    )
    add_missing_indicators: bool = Field(
        default=True,
        description="Whether to generate boolean indicator columns for imputed values.",
    )


class OutlierConfig(BaseModel):
    """Configuration for statistical and threshold-based outlier detection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    method: OutlierMethod = Field(
        default=OutlierMethod.IQR,
        description="Primary outlier detection method.",
    )
    iqr_multiplier: float = Field(
        default=1.5,
        ge=0.5,
        le=5.0,
        description="Multiplier for IQR bounds (typical: 1.5 for outliers, 3.0 for extreme).",
    )
    zscore_threshold: float = Field(
        default=3.0,
        ge=1.0,
        le=10.0,
        description="Absolute z-score threshold for outlier flagging.",
    )
    rolling_window: int = Field(
        default=12,
        ge=3,
        description="Window size for rolling statistical outlier detection.",
    )
    flag_only: bool = Field(
        default=True,
        description="If True, flags outliers in dedicated columns without altering measurements.",
    )


class TimeSeriesConfig(BaseModel):
    """Configuration for time-series alignment, resampling, and aggregation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    resample_rule: str = Field(
        default="5min",
        description="Pandas offset alias for resampling (e.g. '1min', '5min', '15min', '1h').",
    )
    allowed_gap_seconds: float = Field(
        default=15.0,
        ge=1.0,
        description="Acceptable jitter in seconds between consecutive samples before flagging gap.",
    )
    rate_safe_aggregation: bool = Field(
        default=True,
        description="Enforces that percentages and rates are averaged/maxed, never summed.",
    )


class FeatureEngineeringConfig(BaseModel):
    """Configuration for generating downstream ML features."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rolling_windows: List[int] = Field(
        default_factory=lambda: [3, 6, 12],
        description="Rolling window sizes in step counts (strictly past-only).",
    )
    lag_steps: List[int] = Field(
        default_factory=lambda: [1, 2, 3],
        description="Time-series lag shifts (t-1, t-2, etc., strictly positive).",
    )
    include_volatility: bool = Field(
        default=True,
        description="Whether to compute rolling standard deviation for resource volatility.",
    )
    include_min_max: bool = Field(
        default=True,
        description="Whether to compute rolling minimum and maximum metrics.",
    )
    include_trends: bool = Field(
        default=True,
        description="Whether to compute first-difference momentum trends (value[t] - value[t-1]).",
    )
    include_temporal_features: bool = Field(
        default=True,
        description="Whether to extract hour_of_day, day_of_week, and is_weekend.",
    )


class DatasetConfig(BaseModel):
    """Configuration for ML feature matrix construction and data splitting."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scaler_type: ScalerType = Field(
        default=ScalerType.STANDARD,
        description="Feature scaling algorithm (standard, minmax, robust).",
    )
    scaler_feature_range: Tuple[float, float] = Field(
        default=(0.0, 1.0),
        description="Target range for MinMaxScaler.",
    )
    train_ratio: float = Field(
        default=0.70,
        gt=0.0,
        lt=1.0,
        description="Proportion of chronologically oldest samples allocated to training.",
    )
    val_ratio: float = Field(
        default=0.15,
        ge=0.0,
        lt=1.0,
        description="Proportion of middle samples allocated to validation.",
    )
    test_ratio: float = Field(
        default=0.15,
        ge=0.0,
        lt=1.0,
        description="Proportion of newest samples allocated to testing.",
    )
    split_strategy: SplitStrategy = Field(
        default=SplitStrategy.CHRONOLOGICAL,
        description="Strictly chronological split strategy to prevent data leakage.",
    )

    @field_validator("test_ratio")
    @classmethod
    def validate_split_ratios(cls, v: float, info) -> float:
        """Validate that train, val, and test ratios sum to 1.0."""
        train = info.data.get("train_ratio", 0.70)
        val = info.data.get("val_ratio", 0.15)
        total = round(train + val + v, 4)
        if abs(total - 1.0) > 0.001:
            raise ValueError(f"train_ratio ({train}) + val_ratio ({val}) + test_ratio ({v}) must sum to 1.0 (got {total}).")
        return v


class PipelineConfig(BaseModel):
    """Master configuration container for the entire Telemetry Pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline_name: str = Field(default="greenops_telemetry_pipeline")
    data_quality: DataQualityThresholds = Field(default_factory=DataQualityThresholds)
    missing_data: MissingDataConfig = Field(default_factory=MissingDataConfig)
    outliers: OutlierConfig = Field(default_factory=OutlierConfig)
    timeseries: TimeSeriesConfig = Field(default_factory=TimeSeriesConfig)
    features: FeatureEngineeringConfig = Field(default_factory=FeatureEngineeringConfig)
    dataset: DatasetConfig = Field(default_factory=DatasetConfig)
    batch_size: int = Field(default=1000, ge=1, le=100_000)
    preserve_raw_payloads: bool = Field(default=True)
