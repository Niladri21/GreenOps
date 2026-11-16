"""Model Registry and Artifact Management for GreenOps ML Engine."""

from __future__ import annotations

import json
import logging
import pickle
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger("greenops.ml_engine.registry")

try:
    import joblib  # type: ignore
    _USE_JOBLIB = True
except ImportError:
    _USE_JOBLIB = False


@dataclass
class ModelMetadata:
    """Standardized metadata container capturing model training provenance and performance."""

    model_name: str
    model_version: str = "1.0.0"
    target_metric: str = "metric"
    algorithm: str = "regression"
    feature_names: List[str] = field(default_factory=list)
    evaluation_metrics: Dict[str, float] = field(default_factory=dict)
    training_samples: int = 0
    training_timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    hyperparameters: Dict[str, Any] = field(default_factory=dict)
    description: Optional[str] = None

    def __init__(
        self,
        model_name: str,
        model_version: Optional[str] = None,
        version: Optional[str] = None,
        target_metric: str = "metric",
        algorithm: Optional[str] = None,
        model_type: Optional[Any] = None,
        feature_names: Optional[List[str]] = None,
        features_used: Optional[List[str]] = None,
        evaluation_metrics: Optional[Dict[str, float]] = None,
        metrics: Optional[Dict[str, float]] = None,
        training_samples: Optional[int] = None,
        training_sample_count: Optional[int] = None,
        training_timestamp: Optional[datetime] = None,
        hyperparameters: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
    ) -> None:
        self.model_name = model_name
        self.model_version = version or model_version or "1.0.0"
        self.target_metric = target_metric
        algo_val = model_type.value if hasattr(model_type, "value") else str(model_type or algorithm or "regression")
        self.algorithm = algo_val
        self.feature_names = features_used or feature_names or []
        self.evaluation_metrics = metrics or evaluation_metrics or {}
        self.training_samples = training_sample_count if training_sample_count is not None else (training_samples or 0)
        self.training_timestamp = training_timestamp or datetime.now(timezone.utc)
        self.hyperparameters = hyperparameters or {}
        self.description = description

    @property
    def version(self) -> str:
        return self.model_version

    @property
    def metrics(self) -> Dict[str, float]:
        return self.evaluation_metrics

    def to_dict(self) -> Dict[str, Any]:
        """Convert metadata to JSON-serializable dictionary."""
        d = asdict(self)
        d["training_timestamp"] = self.training_timestamp.isoformat()
        d["version"] = self.model_version
        d["metrics"] = self.evaluation_metrics
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ModelMetadata:
        """Construct ModelMetadata from dictionary."""
        copied = dict(data)
        if isinstance(copied.get("training_timestamp"), str):
            copied["training_timestamp"] = datetime.fromisoformat(copied["training_timestamp"])
        return cls(**copied)


class ModelRegistry:
    """Manages model artifacts, versioning, serialization, and retrieval."""

    def __init__(
        self,
        storage_dir: Optional[Union[str, Path]] = None,
        registry_dir: Optional[Union[str, Path]] = None,
    ) -> None:
        chosen_dir = registry_dir or storage_dir or "ml_engine/artifacts"
        self.storage_dir = Path(chosen_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._in_memory_models: Dict[str, Any] = {}
        self._in_memory_metadata: Dict[str, ModelMetadata] = {}

    def _get_key(self, model_name: str, version: str) -> str:
        return f"{model_name}__{version}"

    def save_model(
        self,
        model: Any,
        metadata: ModelMetadata,
        serialize_to_disk: bool = True,
    ) -> str:
        """Persist a model and its metadata."""
        key = self._get_key(metadata.model_name, metadata.model_version)
        self._in_memory_models[key] = model
        self._in_memory_metadata[key] = metadata

        if not serialize_to_disk:
            return f"in-memory:{key}"

        model_dir = self.storage_dir / metadata.model_name / metadata.model_version
        model_dir.mkdir(parents=True, exist_ok=True)

        meta_path = model_dir / "metadata.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(metadata.to_dict(), f, indent=2)

        model_file = model_dir / "model.bin"
        if _USE_JOBLIB:
            joblib.dump(model, model_file)
        else:
            with open(model_file, "wb") as f:
                pickle.dump(model, f)

        logger.info("Saved model %s to %s", key, model_dir)
        return str(model_file)

    def load_model(
        self,
        model_name: str,
        version: str = "latest",
    ) -> Tuple[Any, ModelMetadata]:
        """Load model and metadata by name and version."""
        if version == "latest":
            versions = self.list_versions(model_name)
            if not versions:
                raise FileNotFoundError(f"No versions found for model '{model_name}'.")
            version = versions[-1]

        key = self._get_key(model_name, version)
        if key in self._in_memory_models:
            return self._in_memory_models[key], self._in_memory_metadata[key]

        model_dir = self.storage_dir / model_name / version
        model_file = model_dir / "model.bin"
        meta_file = model_dir / "metadata.json"

        if not model_file.exists() or not meta_file.exists():
            raise FileNotFoundError(f"Model '{model_name}' version '{version}' not found at {model_dir}")

        with open(meta_file, "r", encoding="utf-8") as f:
            meta_dict = json.load(f)
        metadata = ModelMetadata.from_dict(meta_dict)

        if _USE_JOBLIB:
            model = joblib.load(model_file)
        else:
            with open(model_file, "rb") as f:
                model = pickle.load(f)

        self._in_memory_models[key] = model
        self._in_memory_metadata[key] = metadata
        return model, metadata

    def list_models(self) -> List[Dict[str, Any]]:
        """List all models registered either in memory or on disk."""
        models: Dict[str, Dict[str, Any]] = {}
        for k, meta in self._in_memory_metadata.items():
            models[k] = meta.to_dict()

        if self.storage_dir.exists():
            for meta_path in self.storage_dir.glob("**/metadata.json"):
                try:
                    with open(meta_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    k = f"{data.get('model_name')}__{data.get('model_version')}"
                    if k not in models:
                        models[k] = data
                except Exception:
                    continue

        return list(models.values())

    def list_versions(self, model_name: str) -> List[str]:
        """List all available versions for a given model."""
        versions = []
        for k, meta in self._in_memory_metadata.items():
            if meta.model_name == model_name:
                versions.append(meta.model_version)

        model_dir = self.storage_dir / model_name
        if model_dir.exists():
            for child in model_dir.iterdir():
                if child.is_dir() and (child / "metadata.json").exists():
                    v = child.name
                    if v not in versions:
                        versions.append(v)

        return sorted(versions)
