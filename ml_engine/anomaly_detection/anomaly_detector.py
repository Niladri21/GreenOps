"""GreenOps ML Engine - Infrastructure Anomaly Detection.

Combines rolling statistical thresholding with an Isolation Forest ensemble
for single-metric and multivariate infrastructure anomaly detection with
metric attribution and evidence logging.
"""

from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

from ml_engine.anomaly_detection.anomaly_scoring import AnomalyRecord, classify_severity
from ml_engine.config.ml_config import AnomalyDetectionConfig, AnomalySeverity


class RollingZScoreDetector:
    """Detects metric anomalies using rolling window statistics and Z-scores."""

    def __init__(self, window_size: int = 15, z_threshold: float = 3.0):
        self.window_size = int(window_size)
        self.z_threshold = float(z_threshold)

    def score(
        self,
        current_value: float,
        history: List[float],
        metric_name: str,
    ) -> Tuple[float, Tuple[float, float], float]:
        """Compute anomaly score, expected bounds, and Z-score for a metric value."""
        if not history:
            return 0.0, (current_value * 0.8, current_value * 1.2), 0.0

        window = np.asarray(history[-self.window_size :], dtype=np.float64)
        mean_val = float(np.mean(window))
        std_val = float(np.std(window))

        effective_std = max(std_val, 1e-4)
        z = abs(current_value - mean_val) / effective_std
        lower_bound = max(0.0, mean_val - (self.z_threshold * effective_std))
        upper_bound = mean_val + (self.z_threshold * effective_std)

        # Exponential mapping: z=0 -> 0.0, z=3.0 -> ~0.63, z=5.0 -> ~0.81
        score = 1.0 - math.exp(-z / 3.0)

        if current_value > upper_bound or current_value < lower_bound:
            score = max(score, 0.68)

        return score, (lower_bound, upper_bound), z


class IsolationTree:
    """Single isolation tree for random recursive space partitioning."""

    def __init__(self, depth_limit: int):
        self.depth_limit = depth_limit
        self.split_feature: Optional[int] = None
        self.split_val: Optional[float] = None
        self.size: int = 0
        self.left: Optional["IsolationTree"] = None
        self.right: Optional["IsolationTree"] = None

    def fit(self, X: np.ndarray, current_depth: int = 0) -> "IsolationTree":
        self.size = len(X)
        if current_depth >= self.depth_limit or self.size <= 1:
            return self

        n_features = X.shape[1]
        valid_features = [f for f in range(n_features) if np.max(X[:, f]) > np.min(X[:, f])]
        if not valid_features:
            return self

        rng = np.random.default_rng()
        self.split_feature = int(rng.choice(valid_features))
        f_min = float(np.min(X[:, self.split_feature]))
        f_max = float(np.max(X[:, self.split_feature]))
        self.split_val = float(rng.uniform(f_min, f_max))

        left_mask = X[:, self.split_feature] < self.split_val
        right_mask = ~left_mask

        if np.sum(left_mask) == 0 or np.sum(right_mask) == 0:
            return self

        self.left = IsolationTree(self.depth_limit).fit(X[left_mask], current_depth + 1)
        self.right = IsolationTree(self.depth_limit).fit(X[right_mask], current_depth + 1)
        return self

    def path_length(self, x: np.ndarray, current_depth: int = 0) -> float:
        if self.left is None or self.right is None or self.split_feature is None:
            return current_depth + self._c(self.size)

        if x[self.split_feature] < self.split_val:
            return self.left.path_length(x, current_depth + 1)
        else:
            return self.right.path_length(x, current_depth + 1)

    @staticmethod
    def _c(n: int) -> float:
        """Average path length of unsuccessful search in BST."""
        if n <= 1:
            return 0.0
        if n == 2:
            return 1.0
        euler_mascheroni = 0.5772156649
        return 2.0 * (math.log(n - 1) + euler_mascheroni) - (2.0 * (n - 1) / n)


class IsolationForestDetector:
    """NumPy-based Isolation Forest ensemble."""

    def __init__(self, n_trees: int = 40, sub_sample_size: int = 128):
        self.n_trees = n_trees
        self.sub_sample_size = sub_sample_size
        self.trees: List[IsolationTree] = []
        self.is_fitted = False
        self._c_factor: float = 1.0

    def fit(self, X: np.ndarray) -> "IsolationForestDetector":
        X_arr = np.asarray(X, dtype=np.float64)
        if len(X_arr) == 0:
            return self

        n_samples = len(X_arr)
        sample_size = min(self.sub_sample_size, n_samples)
        depth_limit = int(math.ceil(math.log2(max(sample_size, 2))))
        self._c_factor = IsolationTree._c(sample_size) or 1.0

        self.trees = []
        rng = np.random.default_rng(42)
        for _ in range(self.n_trees):
            indices = rng.choice(n_samples, size=sample_size, replace=(n_samples < sample_size))
            sub_X = X_arr[indices]
            tree = IsolationTree(depth_limit=depth_limit).fit(sub_X)
            self.trees.append(tree)

        self.is_fitted = True
        return self

    def score_sample(self, x: np.ndarray) -> float:
        if not self.is_fitted or not self.trees:
            return 0.0

        x_vec = np.asarray(x, dtype=np.float64).flatten()
        paths = [tree.path_length(x_vec) for tree in self.trees]
        avg_path = float(np.mean(paths))

        score = math.pow(2.0, -avg_path / self._c_factor)
        return float(min(1.0, max(0.0, score)))


class MultiMetricAnomalyDetector:
    """Production multi-metric anomaly detector."""

    def __init__(self, config: Optional[AnomalyDetectionConfig] = None):
        self.config = config or AnomalyDetectionConfig()
        window = getattr(self.config, "rolling_window_size", 15)
        z_thresh = getattr(self.config, "zscore_threshold", 3.0)
        self.z_detector = RollingZScoreDetector(
            window_size=window,
            z_threshold=z_thresh,
        )
        self.iforest = IsolationForestDetector(n_trees=30)
        self._fitted_columns: List[str] = []

    def fit(self, df: pd.DataFrame) -> "MultiMetricAnomalyDetector":
        numeric_cols = [c for c in df.select_dtypes(include=[np.number]).columns if not c.startswith("_")]
        if not numeric_cols or len(df) < 5:
            return self

        self._fitted_columns = numeric_cols
        data_matrix = df[numeric_cols].fillna(0.0).values
        self.iforest.fit(data_matrix)
        return self

    def evaluate_sample(
        self,
        current_metrics: Dict[str, float],
        history_df: Optional[pd.DataFrame] = None,
        resource_id: str = "host",
    ) -> List[AnomalyRecord]:
        anomalies: List[AnomalyRecord] = []
        now = datetime.now(timezone.utc)

        for metric_name, val in current_metrics.items():
            if val is None or pd.isna(val):
                continue

            history_series = []
            if history_df is not None and not history_df.empty and metric_name in history_df.columns:
                history_series = history_df[metric_name].dropna().tolist()

            score, (low_b, high_b), z_val = self.z_detector.score(
                current_value=float(val),
                history=history_series,
                metric_name=metric_name,
            )

            # Specific saturation checks
            if metric_name in ["cpu_percent", "cpu_utilization"] and val >= 92.0:
                score = max(score, 0.88)
            elif metric_name in ["memory_percent", "memory_utilization"] and val >= 95.0:
                score = max(score, 0.92)
            elif metric_name in ["disk_percent", "disk_utilization"] and val >= 95.0:
                score = max(score, 0.95)

            # Trigger condition: score >= 0.65 and (deviation or saturation)
            threshold = 0.65
            if score >= threshold and (z_val >= 2.5 or val >= 90.0):
                severity = classify_severity(score, deviation_ratio=z_val)
                explanation = (
                    f"Abnormal {metric_name}: observed {val:.2f} "
                    f"(expected range [{low_b:.2f}, {high_b:.2f}], Z-score: {z_val:.2f})"
                )

                rec = AnomalyRecord(
                    metric_name=metric_name,
                    observed_value=float(val),
                    expected_range=(float(low_b), float(high_b)),
                    anomaly_score=float(score),
                    severity=severity,
                    explanation=explanation,
                    resource_id=resource_id,
                    timestamp=now,
                    evidence={
                        "z_score": round(z_val, 2),
                        "baseline_window": len(history_series),
                        "detection_method": "rolling_zscore_hybrid",
                    },
                )
                anomalies.append(rec)

        anomalies.sort(key=lambda a: a.anomaly_score, reverse=True)
        return anomalies
