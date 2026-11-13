"""
Reusable Anomaly Detection Inference Engine for GreenOps ML Module.
Loads the persisted Isolation Forest artifact and provides validated
batch, time-series, and single-observation prediction interfaces.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Union
import pandas as pd

from ml.models.anomaly_detection.isolation_forest_detector import IsolationForestDetector


DEFAULT_ARTIFACT_PATH = r"ml\artifacts\anomaly\isolation_forest_pipeline.joblib"


class AnomalyPredictor:
    """High-level inference wrapper for GreenOps Isolation Forest anomaly detection."""

    def __init__(self, artifact_path: str = DEFAULT_ARTIFACT_PATH):
        self.artifact_path = artifact_path
        self._detector: Optional[IsolationForestDetector] = None

    @property
    def detector(self) -> IsolationForestDetector:
        if self._detector is None:
            self._detector = IsolationForestDetector.load(self.artifact_path)
        return self._detector

    def predict(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        Predicts anomalies on a telemetry DataFrame and returns structured
        prediction records matching the AnomalyPrediction schema.
        """
        return self.detector.predict_records(df)

    def predict_dataframe(self, df: pd.DataFrame, preserve_input_order: bool = True) -> pd.DataFrame:
        """
        Predicts anomalies on a telemetry DataFrame and returns a DataFrame
        with flags, scores, severity levels, and supporting KPIs.
        """
        return self.detector.predict_df(df, preserve_input_order=preserve_input_order)

    def predict_single(
        self,
        timestamp: Union[str, datetime],
        node_id: str,
        cpu_utilization_pct: float,
        mem_available_gb: float,
        disk_io_wait: float,
        net_in_mbps: float,
    ) -> Dict[str, Any]:
        """
        Convenience inference method for a single telemetry observation.
        Note: Without historical trailing window context, rolling deviation
        features default to 0.0 and scoring relies on verified raw KPIs.
        """
        df = pd.DataFrame([{
            "timestamp": timestamp,
            "node_id": node_id,
            "cpu_utilization_pct": cpu_utilization_pct,
            "mem_available_gb": mem_available_gb,
            "disk_io_wait": disk_io_wait,
            "net_in_mbps": net_in_mbps,
        }])
        return self.predict(df)[0]


def predict_anomalies(
    df: pd.DataFrame,
    artifact_path: str = DEFAULT_ARTIFACT_PATH,
) -> List[Dict[str, Any]]:
    """Functional helper returning standardized anomaly prediction records."""
    predictor = AnomalyPredictor(artifact_path=artifact_path)
    return predictor.predict(df)

