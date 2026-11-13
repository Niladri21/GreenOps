"""ML dataset construction and feature-matrix scaling."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import DatasetConfig, ScalerType
from telemetry_pipeline.dataset.dataset_splitter import MLDatasetSplit
from telemetry_pipeline.preprocessing.scaling import BaseScaler, create_scaler

logger = logging.getLogger("greenops.telemetry_pipeline.dataset.builder")


@dataclass
class PreparedMLDataset:
    """Standardized ML-ready dataset structure separating features from metadata."""

    X: pd.DataFrame
    y: Optional[pd.Series] = None
    metadata: pd.DataFrame = field(default_factory=pd.DataFrame)
    feature_names: List[str] = field(default_factory=list)
    scaler_params: Optional[Dict[str, Any]] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def sample_count(self) -> int:
        return len(self.X)

    @property
    def feature_count(self) -> int:
        return len(self.feature_names)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "sample_count": self.sample_count,
            "feature_count": self.feature_count,
            "feature_names": self.feature_names,
            "has_target": self.y is not None,
            "scaler_type": self.scaler_params.get("type") if self.scaler_params else None,
            "created_at": self.created_at.isoformat(),
        }


class DatasetBuilder:
    """Builds clean feature matrices and applies strictly-fitted scalers for ML training and inference."""

    METADATA_COLUMNS = [
        "resource_id",
        "timestamp_utc",
        "system_hostname",
        "system_operating_system",
        "system_architecture",
        "agent_version",
    ]

    def __init__(self, config: Optional[DatasetConfig] = None) -> None:
        self.config = config or DatasetConfig()

    def build_matrix(
        self,
        df: pd.DataFrame,
        *,
        feature_columns: Optional[Sequence[str]] = None,
        target_column: Optional[str] = None,
        forecast_horizon_steps: int = 0,
    ) -> PreparedMLDataset:
        """Separate numerical features from metadata and construct optional forecast target.

        Args:
            df: Feature-engineered DataFrame.
            feature_columns: Specific features to include (defaults to all numeric non-metadata).
            target_column: Optional target metric (e.g. 'cpu_utilization_percent').
            forecast_horizon_steps: If > 0, shifts target backward so y[t] = metric[t + h].

        Returns:
            PreparedMLDataset: Clean X, y, and metadata.
        """
        if df.empty:
            empty_df = pd.DataFrame()
            return PreparedMLDataset(X=empty_df, metadata=empty_df)

        data = df.copy()
        group_key = "resource_id" if "resource_id" in data.columns else None

        # 1. Extract Target if requested
        y_series: Optional[pd.Series] = None
        if target_column and target_column in data.columns:
            if forecast_horizon_steps > 0:
                # Target is future value at t + h
                if group_key:
                    y_series = data.groupby(group_key)[target_column].shift(-forecast_horizon_steps)
                else:
                    y_series = data[target_column].shift(-forecast_horizon_steps)
            else:
                y_series = data[target_column].copy()

        # 2. Extract Metadata
        meta_cols = [c for c in self.METADATA_COLUMNS if c in data.columns]
        metadata = data[meta_cols].copy()

        # 3. Select Numeric Features
        if feature_columns:
            feat_cols = [c for c in feature_columns if c not in meta_cols]
            for c in feat_cols:
                if c not in data.columns:
                    data[c] = np.nan
        else:
            feat_cols = [
                c for c in data.select_dtypes(include=[np.number]).columns
                if c not in meta_cols and not c.endswith("_is_missing") and not c.endswith("_is_outlier")
            ]

        X_df = data[feat_cols].copy()

        # 4. Filter invalid target rows if target was shifted
        if y_series is not None and forecast_horizon_steps > 0:
            valid_mask = y_series.notna()
            X_df = X_df[valid_mask].reset_index(drop=True)
            y_series = y_series[valid_mask].reset_index(drop=True)
            metadata = metadata[valid_mask].reset_index(drop=True)

        return PreparedMLDataset(
            X=X_df,
            y=y_series,
            metadata=metadata,
            feature_names=feat_cols,
        )

    def fit_transform_splits(
        self,
        split: MLDatasetSplit,
        *,
        scaler_type: Optional[Union[str, ScalerType]] = None,
        feature_columns: Optional[Sequence[str]] = None,
        target_column: Optional[str] = None,
        forecast_horizon_steps: int = 0,
    ) -> Tuple[PreparedMLDataset, PreparedMLDataset, PreparedMLDataset, BaseScaler]:
        """Fit scaler strictly on training split and transform train, val, and test partitions.

        Guarantees zero future data leakage across partition boundaries.
        """
        st = ScalerType(scaler_type) if scaler_type else self.config.scaler_type
        scaler = create_scaler(st, feature_range=self.config.scaler_feature_range)

        # 1. Build unscaled feature matrices
        train_ds = self.build_matrix(
            split.train_df,
            feature_columns=feature_columns,
            target_column=target_column,
            forecast_horizon_steps=forecast_horizon_steps,
        )
        val_ds = self.build_matrix(
            split.val_df,
            feature_columns=train_ds.feature_names,
            target_column=target_column,
            forecast_horizon_steps=forecast_horizon_steps,
        )
        test_ds = self.build_matrix(
            split.test_df,
            feature_columns=train_ds.feature_names,
            target_column=target_column,
            forecast_horizon_steps=forecast_horizon_steps,
        )

        # 2. Fit ONLY on train
        if not train_ds.X.empty:
            scaler.fit(train_ds.X)
            train_ds.X = scaler.transform(train_ds.X)
            train_ds.scaler_params = scaler.get_params()

        # 3. Transform val and test using fitted scaler
        if not val_ds.X.empty:
            val_ds.X = scaler.transform(val_ds.X)
            val_ds.scaler_params = scaler.get_params()

        if not test_ds.X.empty:
            test_ds.X = scaler.transform(test_ds.X)
            test_ds.scaler_params = scaler.get_params()

        return train_ds, val_ds, test_ds, scaler

    def prepare_inference(
        self,
        df: pd.DataFrame,
        scaler: BaseScaler,
        *,
        feature_columns: Sequence[str],
    ) -> PreparedMLDataset:
        """Transform live or streaming telemetry using a pre-fitted scaler for inference."""
        ds = self.build_matrix(df, feature_columns=feature_columns)
        if not ds.X.empty:
            ds.X = scaler.transform(ds.X)
            ds.scaler_params = scaler.get_params()
        return ds
