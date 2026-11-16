"""
Anomaly Detection Output and Metadata Schemas for GreenOps ML Module.
"""

from datetime import datetime
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


SeverityLevel = Literal["normal", "low", "medium", "high", "critical"]


class SupportingKPIs(BaseModel):
    """Verified physical KPI measurements supporting an anomaly prediction."""
    cpu_utilization_pct: float = Field(..., ge=0.0, description="CPU utilization (%)")
    mem_available_gb: float = Field(..., ge=0.0, description="Available memory (GB)")
    disk_io_wait: float = Field(..., ge=0.0, description="Disk I/O wait index")
    net_in_mbps: float = Field(..., ge=0.0, description="Inbound network traffic (MB/s)")


class AnomalyPrediction(BaseModel):
    """Standardized inference output for GreenOps anomaly detection."""
    timestamp: datetime
    node_id: str
    anomaly_flag: int = Field(..., ge=0, le=1, description="1 if anomalous, 0 if normal")
    anomaly_score: float = Field(
        ...,
        description="Centered anomaly score (-decision_function). Positive (> 0.0) indicates anomaly; higher is more anomalous.",
    )
    raw_score_samples: float = Field(
        ...,
        description="Raw scikit-learn IsolationForest score_samples value (lower = shorter path = more anomalous).",
    )
    severity: SeverityLevel = Field(..., description="Severity level derived from training baseline quantiles.")
    supporting_kpis: SupportingKPIs
    model_version: str


class AnomalyModelMetadata(BaseModel):
    """Saved metadata for a trained Isolation Forest artifact."""
    model_version: str
    model_type: str = "IsolationForest"
    created_at: str
    training_datasets: List[str]
    training_rows: int
    features: List[str]
    hyperparameters: Dict[str, object]
    severity_thresholds_raw_score: Dict[str, float]
    score_interpretation: str

