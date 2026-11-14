"""GreenOps Machine Learning Engine.

Energy Prediction, Anomaly Detection, Resource Forecasting & Intelligent Optimization.
"""

from ml_engine.anomaly_detection import (
    AnomalyRecord,
    MultiMetricAnomalyDetector,
    RollingZScoreDetector,
    classify_severity,
)
from ml_engine.config import (
    AnomalyDetectionConfig,
    AnomalySeverity,
    ForecastingConfig,
    HardwarePowerProfile,
    MLEngineConfig,
    ModelType,
    OptimizationConfig,
    RecommendationCategory,
)
from ml_engine.energy import (
    EnergyConsumption,
    EnergyEstimator,
    EnergyForecaster,
    EnergyForecastResult,
    PowerReading,
)
from ml_engine.forecasting import (
    BaseForecaster,
    CPUPredictor,
    DiskPredictor,
    ForecastResult,
    MemoryPredictor,
    NetworkPredictor,
    PersistenceForecaster,
    RidgeRegressionForecaster,
)
from ml_engine.inference import (
    GreenOpsMLEngine,
    InferenceOutput,
)
from ml_engine.model_management import (
    ModelMetadata,
    ModelRegistry,
)
from ml_engine.optimization import (
    OptimizationRecommendation,
    RecommendationEngine,
)
from ml_engine.training import (
    ClassificationMetrics,
    ModelEvaluator,
    ModelTrainer,
    RegressionMetrics,
    TrainingReport,
)

__version__ = "1.0.0"

__all__ = [
    # Top-Level Engine
    "GreenOpsMLEngine",
    "InferenceOutput",
    # Config
    "MLEngineConfig",
    "ForecastingConfig",
    "HardwarePowerProfile",
    "AnomalyDetectionConfig",
    "OptimizationConfig",
    "AnomalySeverity",
    "RecommendationCategory",
    "ModelType",
    # Forecasting
    "ForecastResult",
    "BaseForecaster",
    "RidgeRegressionForecaster",
    "PersistenceForecaster",
    "CPUPredictor",
    "MemoryPredictor",
    "DiskPredictor",
    "NetworkPredictor",
    # Energy
    "PowerReading",
    "EnergyConsumption",
    "EnergyEstimator",
    "EnergyForecaster",
    "EnergyForecastResult",
    # Anomaly Detection
    "AnomalyRecord",
    "classify_severity",
    "RollingZScoreDetector",
    "MultiMetricAnomalyDetector",
    # Optimization
    "OptimizationRecommendation",
    "RecommendationEngine",
    # Training & Evaluation
    "RegressionMetrics",
    "ClassificationMetrics",
    "ModelEvaluator",
    "ModelTrainer",
    "TrainingReport",
    # Registry
    "ModelMetadata",
    "ModelRegistry",
]
