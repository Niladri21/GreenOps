"""Base forecaster interfaces and mathematical regression primitives."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Sequence, Union
import numpy as np
import pandas as pd

logger = logging.getLogger("greenops.ml_engine.forecasting.base")


@dataclass
class ForecastResult:
    """Standardized output container for resource forecasting predictions."""

    resource_id: str = "node"
    metric_name: str = "metric"
    current_value: float = 0.0
    predicted_value: float = 0.0
    delta: float = 0.0
    horizon_minutes: int = 15
    horizon: int = 12
    predictions: List[float] = field(default_factory=list)
    lower_bounds: List[float] = field(default_factory=list)
    upper_bounds: List[float] = field(default_factory=list)
    prediction_timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    model_version: str = "v1.0.0"
    confidence_score: float = 0.85
    trend_direction: str = "stable"
    evidence: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __init__(
        self,
        resource_id: str = "node",
        metric_name: str = "metric",
        current_value: float = 0.0,
        predicted_value: float = 0.0,
        delta: float = 0.0,
        horizon_minutes: int = 15,
        horizon: int = 12,
        predictions: Optional[List[float]] = None,
        lower_bounds: Optional[List[float]] = None,
        upper_bounds: Optional[List[float]] = None,
        prediction_timestamp: Optional[datetime] = None,
        model_version: str = "v1.0.0",
        confidence_score: Optional[float] = None,
        confidence: Optional[float] = None,
        trend_direction: str = "stable",
        evidence: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        self.resource_id = resource_id
        self.metric_name = metric_name
        self.current_value = float(current_value)
        self.predicted_value = float(predicted_value)
        self.delta = float(delta)
        self.horizon_minutes = int(horizon_minutes)
        self.horizon = int(horizon)
        self.predictions = [float(p) for p in (predictions or [])]
        self.lower_bounds = [float(p) for p in (lower_bounds or [])]
        self.upper_bounds = [float(p) for p in (upper_bounds or [])]
        self.prediction_timestamp = prediction_timestamp or datetime.now(timezone.utc)
        self.model_version = model_version
        conf_val = confidence if confidence is not None else (confidence_score if confidence_score is not None else 0.85)
        self.confidence_score = float(conf_val)
        self.trend_direction = trend_direction
        self.evidence = evidence or {}
        self.metadata = metadata or {}

    @property
    def confidence(self) -> float:
        return self.confidence_score

    def to_dict(self) -> Dict[str, Any]:
        """Convert forecast result to dictionary."""
        d = asdict(self)
        d["prediction_timestamp"] = self.prediction_timestamp.isoformat()
        d["current_value"] = round(self.current_value, 2)
        d["predicted_value"] = round(self.predicted_value, 2)
        d["delta"] = round(self.delta, 2)
        d["confidence_score"] = round(self.confidence_score, 4)
        d["confidence"] = round(self.confidence_score, 4)
        d["predictions"] = [round(float(p), 2) for p in self.predictions]
        d["lower_bounds"] = [round(float(p), 2) for p in self.lower_bounds]
        d["upper_bounds"] = [round(float(p), 2) for p in self.upper_bounds]
        return d


class BaseForecaster:
    """Abstract base class for infrastructure time-series resource forecasters."""

    def fit(self, X: Any, y: Optional[Any] = None) -> BaseForecaster:
        raise NotImplementedError

    def predict(self, X: Any) -> Any:
        raise NotImplementedError

    def get_params(self) -> Dict[str, Any]:
        return {}


class RidgeRegressionForecaster(BaseForecaster):
    """L2-regularized Ordinary Least Squares regressor implemented with pure NumPy."""

    def __init__(
        self,
        alpha: float = 1.0,
        fit_intercept: bool = True,
        horizon: int = 12,
    ) -> None:
        self.alpha = float(alpha)
        self.fit_intercept = fit_intercept
        self.horizon = int(horizon)
        self.coef_: Optional[np.ndarray] = None
        self.intercept_: float = 0.0
        self._last_series: Optional[np.ndarray] = None
        self._slope: float = 0.0

    def fit(
        self,
        X: Union[np.ndarray, pd.DataFrame, Sequence[float]],
        y: Optional[Union[np.ndarray, pd.Series, Sequence[float]]] = None,
    ) -> RidgeRegressionForecaster:
        if y is None:
            arr = np.asarray(X, dtype=float).flatten()
            valid = arr[~np.isnan(arr)]
            if len(valid) == 0:
                self._last_series = np.array([])
                return self
            self._last_series = valid
            n = len(valid)
            t = np.arange(n, dtype=float)
            t_mean = np.mean(t)
            y_mean = np.mean(valid)
            t_diff = t - t_mean
            y_diff = valid - y_mean
            denom = np.sum(t_diff**2) + self.alpha
            self._slope = float(np.sum(t_diff * y_diff) / denom) if denom > 1e-9 else 0.0
            self.intercept_ = float(y_mean - (self._slope * t_mean))
            self.coef_ = np.array([self._slope])
            return self

        X_mat = np.asarray(X, dtype=float)
        y_vec = np.asarray(y, dtype=float)

        if len(X_mat) == 0:
            raise ValueError("Cannot fit on empty dataset.")

        valid_mask = ~np.isnan(X_mat).any(axis=1) & ~np.isnan(y_vec)
        X_mat = X_mat[valid_mask]
        y_vec = y_vec[valid_mask]

        if len(X_mat) == 0:
            raise ValueError("No valid non-NaN rows found for regression.")

        n_samples, n_features = X_mat.shape

        if self.fit_intercept:
            X_mean = np.mean(X_mat, axis=0)
            y_mean = np.mean(y_vec)
            X_centered = X_mat - X_mean
            y_centered = y_vec - y_mean
        else:
            X_centered = X_mat
            y_centered = y_vec
            X_mean = np.zeros(n_features)
            y_mean = 0.0

        A = X_centered.T @ X_centered + self.alpha * np.eye(n_features)
        b = X_centered.T @ y_centered
        try:
            self.coef_ = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            self.coef_ = np.linalg.pinv(A) @ b

        if self.fit_intercept:
            self.intercept_ = float(y_mean - np.dot(X_mean, self.coef_))
        else:
            self.intercept_ = 0.0

        return self

    def predict(
        self,
        X_or_horizon: Optional[Union[np.ndarray, pd.DataFrame, int]] = None,
        horizon: Optional[int] = None,
    ) -> Any:
        target_h = horizon or (X_or_horizon if isinstance(X_or_horizon, int) else self.horizon)

        if isinstance(X_or_horizon, (np.ndarray, pd.DataFrame)) and getattr(X_or_horizon, "ndim", 1) >= 2:
            if self.coef_ is None:
                raise RuntimeError("Forecaster is not fitted yet.")
            X_mat = np.nan_to_num(np.asarray(X_or_horizon, dtype=float), nan=0.0)
            return (X_mat @ self.coef_) + self.intercept_

        h = max(1, int(target_h))
        if self._last_series is None or len(self._last_series) == 0:
            preds = [0.0] * h
            return ForecastResult(
                predictions=preds,
                lower_bounds=[0.0] * h,
                upper_bounds=[0.0] * h,
                confidence_score=0.1,
                horizon=h,
            )

        curr = float(self._last_series[-1])
        n = len(self._last_series)
        preds = []
        std_noise = float(np.std(self._last_series)) if n > 1 else 1.0
        for step in range(1, h + 1):
            projected = self.intercept_ + self._slope * (n - 1 + step)
            preds.append(float(projected))

        delta = preds[-1] - curr
        trend = "increasing" if delta > 1.0 else ("decreasing" if delta < -1.0 else "stable")
        lower_b = [p - (1.96 * std_noise) for p in preds]
        upper_b = [p + (1.96 * std_noise) for p in preds]

        return ForecastResult(
            current_value=curr,
            predicted_value=preds[-1],
            delta=delta,
            horizon=h,
            predictions=preds,
            lower_bounds=lower_b,
            upper_bounds=upper_b,
            confidence_score=0.88,
            trend_direction=trend,
        )

    def fit_predict(
        self,
        y: Sequence[float],
        horizon: int = 12,
    ) -> ForecastResult:
        self.horizon = horizon
        self.fit(y)
        return self.predict(horizon=horizon)

    def get_params(self) -> Dict[str, Any]:
        return {
            "type": "RidgeRegressionForecaster",
            "alpha": self.alpha,
            "fit_intercept": self.fit_intercept,
            "horizon": self.horizon,
        }


class PersistenceForecaster(BaseForecaster):
    """Baseline forward carry forecaster: predicted[t + h] = current[t]."""

    def __init__(self, horizon: int = 12) -> None:
        self.horizon = int(horizon)
        self._last_val: float = 0.0
        self._has_data: bool = False

    def fit(self, X: Any, y: Optional[Any] = None) -> PersistenceForecaster:
        if y is not None:
            y_arr = np.asarray(y, dtype=float).flatten()
            if len(y_arr) > 0:
                self._last_val = float(y_arr[-1])
                self._has_data = True
            return self

        arr = np.asarray(X, dtype=float).flatten()
        valid = arr[~np.isnan(arr)]
        if len(valid) > 0:
            self._last_val = float(valid[-1])
            self._has_data = True
        else:
            self._last_val = 0.0
            self._has_data = False
        return self

    def predict(
        self,
        X_or_horizon: Optional[Union[np.ndarray, pd.DataFrame, int]] = None,
        horizon: Optional[int] = None,
    ) -> Any:
        if isinstance(X_or_horizon, (np.ndarray, pd.DataFrame)) and getattr(X_or_horizon, "ndim", 1) >= 2:
            X_mat = np.asarray(X_or_horizon, dtype=float)
            return X_mat[:, -1]

        target_h = horizon or (X_or_horizon if isinstance(X_or_horizon, int) else self.horizon)
        h = max(1, int(target_h))
        preds = [self._last_val] * h
        conf = 0.5 if self._has_data else 0.1

        return ForecastResult(
            current_value=self._last_val,
            predicted_value=self._last_val,
            delta=0.0,
            horizon=h,
            predictions=preds,
            lower_bounds=preds,
            upper_bounds=preds,
            confidence_score=conf,
            trend_direction="stable",
        )

    def fit_predict(self, y: Sequence[float], horizon: int = 12) -> ForecastResult:
        self.horizon = horizon
        self.fit(y)
        return self.predict(horizon=horizon)
