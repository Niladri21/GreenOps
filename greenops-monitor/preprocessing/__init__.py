"""GreenOps Monitor Preprocessing Subpackage."""

from __future__ import annotations

try:
    from .cleaning import clean_telemetry_dataframe
    from .dataset import build_feature_matrix, split_time_series_dataset
    from .features import (
        add_lag_features,
        add_rate_of_change,
        add_rolling_features,
        add_temporal_features,
    )
except ImportError:
    from preprocessing.cleaning import clean_telemetry_dataframe  # type: ignore
    from preprocessing.dataset import build_feature_matrix, split_time_series_dataset  # type: ignore
    from preprocessing.features import (  # type: ignore
        add_lag_features,
        add_rate_of_change,
        add_rolling_features,
        add_temporal_features,
    )

__all__ = [
    "clean_telemetry_dataframe",
    "add_temporal_features",
    "add_lag_features",
    "add_rolling_features",
    "add_rate_of_change",
    "build_feature_matrix",
    "split_time_series_dataset",
]
