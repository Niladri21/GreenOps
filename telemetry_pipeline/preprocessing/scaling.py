"""Feature scaling utilities for GreenOps ML preprocessing.

Supports:
- StandardScaler: Zero-mean, unit-variance z-score standardization.
- MinMaxScaler: Linear bounding within a configurable feature range [a, b].
- RobustScaler: Median and Interquartile Range (IQR) scaling robust to outliers.

Provides a unified scikit-learn compatible interface (fit, transform, fit_transform,
inverse_transform) with pure NumPy/Pandas mathematical fallbacks and state serialization.
"""

from __future__ import annotations

import logging
import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from telemetry_pipeline.config.pipeline_config import ScalerType

logger = logging.getLogger("greenops.telemetry_pipeline.preprocessing.scaling")


class BaseScaler:
    """Abstract base scaler contract."""

    def fit(self, X: Union[pd.DataFrame, np.ndarray]) -> BaseScaler:
        raise NotImplementedError

    def transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        raise NotImplementedError

    def fit_transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        return self.fit(X).transform(X)

    def inverse_transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        raise NotImplementedError

    def get_params(self) -> Dict[str, Any]:
        raise NotImplementedError

    def set_params(self, params: Dict[str, Any]) -> None:
        raise NotImplementedError


class StandardScaler(BaseScaler):
    """Standardize features by removing the mean and scaling to unit variance."""

    def __init__(self, with_mean: bool = True, with_std: bool = True) -> None:
        self.with_mean = with_mean
        self.with_std = with_std
        self.mean_: Optional[np.ndarray] = None
        self.scale_: Optional[np.ndarray] = None
        self.feature_names_in_: Optional[List[str]] = None

    def fit(self, X: Union[pd.DataFrame, np.ndarray]) -> StandardScaler:
        """Compute the mean and std to be used for later scaling."""
        is_df = isinstance(X, pd.DataFrame)
        if is_df:
            self.feature_names_in_ = list(X.columns)
            arr = X.to_numpy(dtype=float, na_value=np.nan)
        else:
            arr = np.asarray(X, dtype=float)

        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", category=RuntimeWarning)
            all_nan = np.all(np.isnan(arr), axis=0)
            raw_mean = np.nanmean(arr, axis=0) if self.with_mean else np.zeros(arr.shape[1])
            self.mean_ = np.where(all_nan, 0.0, raw_mean)
            raw_var = np.nanvar(arr, axis=0) if self.with_std else np.ones(arr.shape[1])
            var = np.where(all_nan, 1.0, raw_var)

        # Handle constant/zero-variance features cleanly
        scale = np.sqrt(var)
        scale[scale == 0.0] = 1.0
        scale[np.isnan(scale)] = 1.0
        self.scale_ = scale
        return self

    def transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Perform standardization by centering and scaling."""
        if self.mean_ is None or self.scale_ is None:
            raise RuntimeError("StandardScaler instance is not fitted yet. Call 'fit' first.")

        is_df = isinstance(X, pd.DataFrame)
        if is_df and self.feature_names_in_:
            X = X.reindex(columns=self.feature_names_in_, fill_value=0.0)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)
        if np.any(np.isnan(arr)) and self.mean_ is not None:
            arr = np.where(np.isnan(arr), self.mean_, arr)

        res = (arr - self.mean_) / self.scale_
        if is_df:
            cols = self.feature_names_in_ if self.feature_names_in_ and len(self.feature_names_in_) == res.shape[1] else X.columns
            return pd.DataFrame(res, index=X.index, columns=cols)
        return res

    def inverse_transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Scale back the data to the original representation."""
        if self.mean_ is None or self.scale_ is None:
            raise RuntimeError("StandardScaler instance is not fitted yet.")

        is_df = isinstance(X, pd.DataFrame)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)

        res = (arr * self.scale_) + self.mean_
        if is_df:
            return pd.DataFrame(res, index=X.index, columns=X.columns)
        return res

    def get_params(self) -> Dict[str, Any]:
        return {
            "type": "StandardScaler",
            "mean_": self.mean_.tolist() if self.mean_ is not None else None,
            "scale_": self.scale_.tolist() if self.scale_ is not None else None,
            "feature_names_in_": self.feature_names_in_,
        }

    def set_params(self, params: Dict[str, Any]) -> None:
        if params.get("mean_") is not None:
            self.mean_ = np.array(params["mean_"], dtype=float)
        if params.get("scale_") is not None:
            self.scale_ = np.array(params["scale_"], dtype=float)
        self.feature_names_in_ = params.get("feature_names_in_")


class MinMaxScaler(BaseScaler):
    """Transform features by scaling each feature to a given range [min, max]."""

    def __init__(self, feature_range: Tuple[float, float] = (0.0, 1.0)) -> None:
        self.feature_range = feature_range
        self.data_min_: Optional[np.ndarray] = None
        self.data_max_: Optional[np.ndarray] = None
        self.data_range_: Optional[np.ndarray] = None
        self.scale_: Optional[np.ndarray] = None
        self.min_: Optional[np.ndarray] = None
        self.feature_names_in_: Optional[List[str]] = None

    def fit(self, X: Union[pd.DataFrame, np.ndarray]) -> MinMaxScaler:
        """Compute the minimum and maximum to be used for later scaling."""
        is_df = isinstance(X, pd.DataFrame)
        if is_df:
            self.feature_names_in_ = list(X.columns)
            arr = X.to_numpy(dtype=float, na_value=np.nan)
        else:
            arr = np.asarray(X, dtype=float)

        self.data_min_ = np.nanmin(arr, axis=0)
        self.data_max_ = np.nanmax(arr, axis=0)
        self.data_range_ = self.data_max_ - self.data_min_

        # Avoid divide-by-zero for constant columns
        safe_range = self.data_range_.copy()
        safe_range[safe_range == 0.0] = 1.0
        safe_range[np.isnan(safe_range)] = 1.0

        fr_min, fr_max = self.feature_range
        self.scale_ = (fr_max - fr_min) / safe_range
        self.min_ = fr_min - (self.data_min_ * self.scale_)
        return self

    def transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Scale features of X according to feature_range."""
        if self.scale_ is None or self.min_ is None:
            raise RuntimeError("MinMaxScaler instance is not fitted yet.")

        is_df = isinstance(X, pd.DataFrame)
        if is_df and self.feature_names_in_:
            X = X.reindex(columns=self.feature_names_in_, fill_value=0.0)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)
        if np.any(np.isnan(arr)) and self.data_min_ is not None:
            arr = np.where(np.isnan(arr), self.data_min_, arr)

        res = (arr * self.scale_) + self.min_
        if is_df:
            cols = self.feature_names_in_ if self.feature_names_in_ and len(self.feature_names_in_) == res.shape[1] else X.columns
            return pd.DataFrame(res, index=X.index, columns=cols)
        return res

    def inverse_transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Undo the scaling of X according to feature_range."""
        if self.scale_ is None or self.min_ is None:
            raise RuntimeError("MinMaxScaler instance is not fitted yet.")

        is_df = isinstance(X, pd.DataFrame)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)

        res = (arr - self.min_) / self.scale_
        if is_df:
            return pd.DataFrame(res, index=X.index, columns=X.columns)
        return res

    def get_params(self) -> Dict[str, Any]:
        return {
            "type": "MinMaxScaler",
            "feature_range": self.feature_range,
            "data_min_": self.data_min_.tolist() if self.data_min_ is not None else None,
            "data_max_": self.data_max_.tolist() if self.data_max_ is not None else None,
            "scale_": self.scale_.tolist() if self.scale_ is not None else None,
            "min_": self.min_.tolist() if self.min_ is not None else None,
            "feature_names_in_": self.feature_names_in_,
        }

    def set_params(self, params: Dict[str, Any]) -> None:
        self.feature_range = tuple(params.get("feature_range", (0.0, 1.0)))
        if params.get("data_min_") is not None:
            self.data_min_ = np.array(params["data_min_"], dtype=float)
        if params.get("data_max_") is not None:
            self.data_max_ = np.array(params["data_max_"], dtype=float)
        if params.get("scale_") is not None:
            self.scale_ = np.array(params["scale_"], dtype=float)
        if params.get("min_") is not None:
            self.min_ = np.array(params["min_"], dtype=float)
        self.feature_names_in_ = params.get("feature_names_in_")


class RobustScaler(BaseScaler):
    """Scale features using statistics that are robust to outliers (median and IQR)."""

    def __init__(self, with_centering: bool = True, with_scaling: bool = True) -> None:
        self.with_centering = with_centering
        self.with_scaling = with_scaling
        self.center_: Optional[np.ndarray] = None
        self.scale_: Optional[np.ndarray] = None
        self.feature_names_in_: Optional[List[str]] = None

    def fit(self, X: Union[pd.DataFrame, np.ndarray]) -> RobustScaler:
        """Compute the median and quantiles to be used for scaling."""
        is_df = isinstance(X, pd.DataFrame)
        if is_df:
            self.feature_names_in_ = list(X.columns)
            arr = X.to_numpy(dtype=float, na_value=np.nan)
        else:
            arr = np.asarray(X, dtype=float)

        self.center_ = np.nanmedian(arr, axis=0) if self.with_centering else np.zeros(arr.shape[1])
        q25 = np.nanpercentile(arr, 25, axis=0)
        q75 = np.nanpercentile(arr, 75, axis=0)
        iqr = q75 - q25
        iqr[iqr == 0.0] = 1.0
        iqr[np.isnan(iqr)] = 1.0
        self.scale_ = iqr if self.with_scaling else np.ones(arr.shape[1])
        return self

    def transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Center and scale the data."""
        if self.center_ is None or self.scale_ is None:
            raise RuntimeError("RobustScaler instance is not fitted yet.")

        is_df = isinstance(X, pd.DataFrame)
        if is_df and self.feature_names_in_:
            X = X.reindex(columns=self.feature_names_in_, fill_value=0.0)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)
        if np.any(np.isnan(arr)) and self.center_ is not None:
            arr = np.where(np.isnan(arr), self.center_, arr)

        res = (arr - self.center_) / self.scale_
        if is_df:
            cols = self.feature_names_in_ if self.feature_names_in_ and len(self.feature_names_in_) == res.shape[1] else X.columns
            return pd.DataFrame(res, index=X.index, columns=cols)
        return res

    def inverse_transform(self, X: Union[pd.DataFrame, np.ndarray]) -> Union[pd.DataFrame, np.ndarray]:
        """Scale back the data to the original representation."""
        if self.center_ is None or self.scale_ is None:
            raise RuntimeError("RobustScaler instance is not fitted yet.")

        is_df = isinstance(X, pd.DataFrame)
        arr = X.to_numpy(dtype=float, na_value=np.nan) if is_df else np.asarray(X, dtype=float)

        res = (arr * self.scale_) + self.center_
        if is_df:
            return pd.DataFrame(res, index=X.index, columns=X.columns)
        return res

    def get_params(self) -> Dict[str, Any]:
        return {
            "type": "RobustScaler",
            "center_": self.center_.tolist() if self.center_ is not None else None,
            "scale_": self.scale_.tolist() if self.scale_ is not None else None,
            "feature_names_in_": self.feature_names_in_,
        }

    def set_params(self, params: Dict[str, Any]) -> None:
        if params.get("center_") is not None:
            self.center_ = np.array(params["center_"], dtype=float)
        if params.get("scale_") is not None:
            self.scale_ = np.array(params["scale_"], dtype=float)
        self.feature_names_in_ = params.get("feature_names_in_")


def create_scaler(scaler_type: Union[str, ScalerType], **kwargs: Any) -> BaseScaler:
    """Factory helper to instantiate a configured scaler."""
    st = ScalerType(scaler_type)
    if st == ScalerType.STANDARD:
        valid_kwargs = {k: v for k, v in kwargs.items() if k in ["with_mean", "with_std"]}
        return StandardScaler(**valid_kwargs)
    elif st == ScalerType.MINMAX:
        valid_kwargs = {k: v for k, v in kwargs.items() if k in ["feature_range"]}
        return MinMaxScaler(**valid_kwargs)
    elif st == ScalerType.ROBUST:
        valid_kwargs = {k: v for k, v in kwargs.items() if k in ["with_centering", "with_scaling"]}
        return RobustScaler(**valid_kwargs)
    raise ValueError(f"Unsupported scaler type: {scaler_type}")
