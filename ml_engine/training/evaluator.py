"""GreenOps ML Engine - Model Evaluation Framework.

Provides rigorous mathematical metrics calculation for regression forecasting
(MAE, MSE, RMSE, R²) and anomaly detection (Precision, Recall, F1, FPR)
with chronological splitting to prevent data leakage.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
import numpy as np


@dataclass
class RegressionMetrics:
    """Standard evaluation metrics for time-series regression."""

    mae: float
    mse: float
    rmse: float
    r2: float
    sample_count: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mae": round(self.mae, 4),
            "mse": round(self.mse, 4),
            "rmse": round(self.rmse, 4),
            "r2": round(self.r2, 4),
            "sample_count": self.sample_count,
        }


@dataclass
class ClassificationMetrics:
    """Evaluation metrics for binary anomaly classification."""

    precision: float
    recall: float
    f1_score: float
    false_positive_rate: float
    sample_count: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1_score": round(self.f1_score, 4),
            "false_positive_rate": round(self.false_positive_rate, 4),
            "sample_count": self.sample_count,
        }


class ModelEvaluator:
    """Calculates standardized statistical evaluation metrics."""

    @staticmethod
    def chronological_split(
        data: np.ndarray,
        test_ratio: float = 0.2,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Split sequential time-series chronologically to prevent lookahead data leakage."""
        n = len(data)
        split_idx = int(n * (1.0 - test_ratio))
        return data[:split_idx], data[split_idx:]

    @staticmethod
    def evaluate_regression(
        y_true: np.ndarray,
        y_pred: np.ndarray,
    ) -> RegressionMetrics:
        """Calculate MAE, MSE, RMSE, and R² for predictions against ground truth."""
        y_t = np.asarray(y_true, dtype=np.float64).flatten()
        y_p = np.asarray(y_pred, dtype=np.float64).flatten()

        n = len(y_t)
        if n == 0 or len(y_p) == 0:
            return RegressionMetrics(mae=0.0, mse=0.0, rmse=0.0, r2=0.0, sample_count=0)

        min_len = min(n, len(y_p))
        y_t = y_t[:min_len]
        y_p = y_p[:min_len]

        errors = y_p - y_t
        mae = float(np.mean(np.abs(errors)))
        mse = float(np.mean(errors**2))
        rmse = float(np.sqrt(mse))

        # R² = 1 - (SS_res / SS_tot)
        ss_res = np.sum(errors**2)
        mean_t = np.mean(y_t)
        ss_tot = np.sum((y_t - mean_t) ** 2)

        if ss_tot > 1e-9:
            r2 = float(1.0 - (ss_res / ss_tot))
        else:
            r2 = 1.0 if ss_res < 1e-9 else 0.0

        return RegressionMetrics(
            mae=mae,
            mse=mse,
            rmse=rmse,
            r2=r2,
            sample_count=min_len,
        )

    @staticmethod
    def evaluate_anomaly_detection(
        y_true: List[int],
        y_pred: List[int],
    ) -> ClassificationMetrics:
        """Calculate Precision, Recall, F1-Score, and FPR for anomaly detection.

        Assumes 1 = Anomaly, 0 = Normal.
        """
        y_t = np.asarray(y_true, dtype=np.int32).flatten()
        y_p = np.asarray(y_pred, dtype=np.int32).flatten()

        n = min(len(y_t), len(y_p))
        if n == 0:
            return ClassificationMetrics(
                precision=0.0, recall=0.0, f1_score=0.0, false_positive_rate=0.0, sample_count=0
            )

        y_t = y_t[:n]
        y_p = y_p[:n]

        tp = int(np.sum((y_t == 1) & (y_p == 1)))
        fp = int(np.sum((y_t == 0) & (y_p == 1)))
        fn = int(np.sum((y_t == 1) & (y_p == 0)))
        tn = int(np.sum((y_t == 0) & (y_p == 0)))

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (
            2.0 * (precision * recall) / (precision + recall)
            if (precision + recall) > 0
            else 0.0
        )
        fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

        return ClassificationMetrics(
            precision=float(precision),
            recall=float(recall),
            f1_score=float(f1),
            false_positive_rate=float(fpr),
            sample_count=n,
        )
