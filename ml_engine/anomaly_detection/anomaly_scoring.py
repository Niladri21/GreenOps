"""GreenOps ML Engine - Anomaly Scoring & Representation.

Defines anomaly evaluation records, severity categorization,
metric attribution, and evidence tracking.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
import uuid

from ml_engine.config.ml_config import AnomalySeverity


@dataclass
class AnomalyRecord:
    """Detailed record of a detected infrastructure anomaly."""

    metric_name: str
    observed_value: float
    expected_range: Tuple[float, float]
    anomaly_score: float  # Normalized 0.0 (normal) to 1.0 (most severe anomaly)
    severity: AnomalySeverity
    explanation: str
    resource_id: str = "system"
    anomaly_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert anomaly record to dictionary."""
        return {
            "anomaly_id": self.anomaly_id,
            "timestamp": self.timestamp.isoformat(),
            "resource_id": self.resource_id,
            "metric_name": self.metric_name,
            "observed_value": round(self.observed_value, 4),
            "expected_range": [round(self.expected_range[0], 4), round(self.expected_range[1], 4)],
            "anomaly_score": round(self.anomaly_score, 4),
            "severity": self.severity.value,
            "explanation": self.explanation,
            "evidence": self.evidence,
        }


def classify_severity(score: float, deviation_ratio: float = 1.0) -> AnomalySeverity:
    """Classify anomaly severity based on normalized anomaly score and deviation scale.

    Parameters
    ----------
    score : float
        Anomaly score between 0.0 and 1.0.
    deviation_ratio : float
        Magnitude of deviation beyond normal threshold bounds.
    """
    if score < 0.6:
        return AnomalySeverity.NORMAL
    if score < 0.72:
        return AnomalySeverity.LOW
    if score < 0.85:
        return AnomalySeverity.MEDIUM
    if score < 0.95 or deviation_ratio > 3.0:
        return AnomalySeverity.HIGH
    return AnomalySeverity.CRITICAL
