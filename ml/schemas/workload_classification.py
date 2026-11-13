"""Workload Classification / Clustering Schemas for GreenOps ML Module (Phase 4)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class WorkloadClusterPrediction(BaseModel):
    """Unsupervised cluster assignment for an observation window.

    Explicitly separates nearest K-Means centroid assignment from supervised labels
    and avoids fabricated confidence probabilities.
    """

    timestamp: datetime
    assignment_type: str = Field(
        "unsupervised_kmeans_cluster",
        description="Explicitly identifies output as unsupervised cluster assignment.",
    )
    cluster_id: int = Field(..., ge=0)
    descriptive_label: str
    centroid_distance: float = Field(..., ge=0.0, description="Euclidean distance in scaled feature space.")
    distance_threshold_p99: Optional[float] = Field(
        None,
        description="99th-percentile validation centroid distance reference.",
    )
    is_distant_outlier: bool = Field(
        False,
        description="True if centroid_distance exceeds validation p99 reference threshold.",
    )
    warning: Optional[str] = None
    measured_cpu_utilization_pct: float = Field(..., ge=0.0)
    measured_mem_used_gib: float = Field(..., ge=0.0)
    model_version: str


class WorkloadClusteringMetadata(BaseModel):
    """Persisted metadata contract for K-Means workload clustering artifacts."""

    algorithm: str = "KMeans"
    model_version: str
    created_at: str
    n_clusters: int = Field(..., ge=2)
    hyperparameters: Dict[str, Any]
    scaling_method: str = "StandardScaler"
    feature_names: List[str]
    removed_features_rationale: List[str]
    training_data_description: Dict[str, Any]
    split_time_ranges: Dict[str, Dict[str, Any]]
    centroids_scaled: Dict[str, Dict[str, float]]
    centroids_original_units: Dict[str, Dict[str, float]]
    validation_p99_centroid_distance: Optional[float] = None
    evaluation_metrics: Dict[str, Any]
    cluster_profiles: Dict[str, Dict[str, Any]]
    limitations: List[str]

