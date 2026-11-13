"""Master Telemetry Pipeline Orchestrator for GreenOps.

Connects all modular stages:
Monitoring Agent Telemetry
       │
       ▼
Telemetry Ingestion (Multi-format, quarantine handling)
       │
       ▼
Telemetry Normalization (Units, UTC timestamps, canonical names)
       │
       ▼
Schema & Data Quality Validation (Range checks, duplicate purging, audit report)
       │
       ▼
Missing Data Handling (Leak-free forward-fill, interpolation, indicators)
       │
       ▼
Outlier Detection (IQR, Z-score, rolling stats without destructive deletion)
       │
       ▼
Time-Series Resampling & Safe Aggregation (No rate summing)
       │
       ▼
Feature Engineering (Rolling stats, lags, volatility, trends, temporal)
       │
       ▼
ML Dataset Preparation & Chronological Splitting (Train, Val, Test, Inference)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import pandas as pd

from telemetry_pipeline.config.pipeline_config import PipelineConfig
from telemetry_pipeline.dataset.dataset_builder import DatasetBuilder, PreparedMLDataset
from telemetry_pipeline.dataset.dataset_splitter import DatasetSplitter, MLDatasetSplit
from telemetry_pipeline.feature_engineering.feature_extractor import TelemetryFeatureExtractor
from telemetry_pipeline.ingestion.telemetry_ingestion import IngestionResult, TelemetryIngestor
from telemetry_pipeline.normalization.normalizer import TelemetryNormalizer
from telemetry_pipeline.preprocessing.missing_values import MissingValueHandler
from telemetry_pipeline.preprocessing.outlier_detection import OutlierDetector
from telemetry_pipeline.preprocessing.scaling import BaseScaler
from telemetry_pipeline.timeseries.aggregation import TimeSeriesAggregator
from telemetry_pipeline.timeseries.resampling import TimeSeriesResampler
from telemetry_pipeline.validation.data_quality import DataQualityEngine, DataQualityReport
from telemetry_pipeline.validation.schema_validator import SchemaValidator

logger = logging.getLogger("greenops.telemetry_pipeline")


@dataclass
class PipelineExecutionResult:
    """Master result container returned by a full telemetry pipeline batch execution."""

    batch_id: str
    ingestion: IngestionResult
    quality_report: DataQualityReport
    normalized_df: pd.DataFrame
    featured_df: pd.DataFrame
    split_info: MLDatasetSplit
    train_dataset: PreparedMLDataset
    val_dataset: PreparedMLDataset
    test_dataset: PreparedMLDataset
    fitted_scaler: BaseScaler
    executed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_summary_dict(self) -> Dict[str, Any]:
        """Serialize pipeline execution summary."""
        return {
            "batch_id": self.batch_id,
            "ingestion": self.ingestion.to_summary_dict(),
            "data_quality": self.quality_report.to_dict(),
            "total_normalized_rows": len(self.normalized_df),
            "total_featured_rows": len(self.featured_df),
            "feature_count": self.train_dataset.feature_count,
            "split_summary": self.split_info.to_summary_dict(),
            "executed_at": self.executed_at.isoformat(),
        }


class TelemetryPipeline:
    """Production-grade pipeline orchestrator for telemetry normalization and ML preprocessing."""

    def __init__(self, config: Optional[PipelineConfig] = None) -> None:
        self.config = config or PipelineConfig()
        self.ingestor = TelemetryIngestor()
        self.normalizer = TelemetryNormalizer()
        self.schema_validator = SchemaValidator()
        self.quality_engine = DataQualityEngine(self.config.data_quality)
        self.missing_handler = MissingValueHandler(self.config.missing_data)
        self.outlier_detector = OutlierDetector(self.config.outliers)
        self.aggregator = TimeSeriesAggregator()
        self.resampler = TimeSeriesResampler()
        self.feature_extractor = TelemetryFeatureExtractor(self.config.features)
        self.splitter = DatasetSplitter(self.config.dataset)
        self.dataset_builder = DatasetBuilder(self.config.dataset)

    def run(
        self,
        raw_items: Iterable[Any],
        *,
        target_column: Optional[str] = None,
        forecast_horizon_steps: int = 0,
        feature_columns: Optional[Sequence[str]] = None,
    ) -> PipelineExecutionResult:
        """Execute end-to-end processing pipeline on a telemetry batch."""
        # 1. Ingestion
        ingestion_res = self.ingestor.ingest_batch(raw_items)
        if not ingestion_res.valid_records:
            empty_df = pd.DataFrame()
            empty_ds = PreparedMLDataset(X=empty_df)
            empty_split = MLDatasetSplit(train_df=empty_df, val_df=empty_df, test_df=empty_df)
            from telemetry_pipeline.preprocessing.scaling import create_scaler
            empty_scaler = create_scaler(self.config.dataset.scaler_type)
            return PipelineExecutionResult(
                batch_id=ingestion_res.batch_id,
                ingestion=ingestion_res,
                quality_report=DataQualityReport(total_records=0),
                normalized_df=empty_df,
                featured_df=empty_df,
                split_info=empty_split,
                train_dataset=empty_ds,
                val_dataset=empty_ds,
                test_dataset=empty_ds,
                fitted_scaler=empty_scaler,
            )

        # 2. Normalization
        norm_df = self.normalizer.normalize_batch(ingestion_res.valid_records)

        # 3. Data Quality & Cleansing
        cleaned_df, quality_report = self.quality_engine.clean(
            norm_df,
            deduplicate=True,
            mask_impossible=True,
            keep_duplicate="last",
        )

        # 4. Missing Data Imputation
        imputed_df = self.missing_handler.process(
            cleaned_df,
            strategy=self.config.missing_data.default_strategy,
            max_stale_steps=self.config.missing_data.max_stale_steps,
            add_indicators=self.config.missing_data.add_missing_indicators,
        )

        # 5. Outlier Detection (non-destructive flag annotations)
        flagged_df = self.outlier_detector.detect(
            imputed_df,
            method=self.config.outliers.method,
            iqr_multiplier=self.config.outliers.iqr_multiplier,
            zscore_threshold=self.config.outliers.zscore_threshold,
        )

        # 6. Feature Engineering
        featured_df = self.feature_extractor.extract_features(
            flagged_df,
            rolling_windows=self.config.features.rolling_windows,
            lag_steps=self.config.features.lag_steps,
            include_volatility=self.config.features.include_volatility,
            include_min_max=self.config.features.include_min_max,
            include_trends=self.config.features.include_trends,
            include_temporal=self.config.features.include_temporal_features,
        )

        # 7. Dataset Chronological Splitting
        split = self.splitter.split(
            featured_df,
            strategy=self.config.dataset.split_strategy,
            train_ratio=self.config.dataset.train_ratio,
            val_ratio=self.config.dataset.val_ratio,
            test_ratio=self.config.dataset.test_ratio,
        )

        # 8. Feature Matrix Assembly & Strict Scaler Fitting (fitted ONLY on train)
        train_ds, val_ds, test_ds, fitted_scaler = self.dataset_builder.fit_transform_splits(
            split,
            scaler_type=self.config.dataset.scaler_type,
            feature_columns=feature_columns,
            target_column=target_column,
            forecast_horizon_steps=forecast_horizon_steps,
        )

        return PipelineExecutionResult(
            batch_id=ingestion_res.batch_id,
            ingestion=ingestion_res,
            quality_report=quality_report,
            normalized_df=cleaned_df,
            featured_df=featured_df,
            split_info=split,
            train_dataset=train_ds,
            val_dataset=val_ds,
            test_dataset=test_ds,
            fitted_scaler=fitted_scaler,
        )

    def prepare_for_inference(
        self,
        raw_items: Iterable[Any],
        fitted_scaler: BaseScaler,
        feature_columns: Sequence[str],
    ) -> PreparedMLDataset:
        """Transform live streaming telemetry into inference-ready scaled feature matrix."""
        ingestion_res = self.ingestor.ingest_batch(raw_items)
        if not ingestion_res.valid_records:
            empty_df = pd.DataFrame()
            return PreparedMLDataset(X=empty_df)

        norm_df = self.normalizer.normalize_batch(ingestion_res.valid_records)
        cleaned_df, _ = self.quality_engine.clean(norm_df, deduplicate=False, mask_impossible=True)
        imputed_df = self.missing_handler.process(cleaned_df)
        featured_df = self.feature_extractor.extract_features(imputed_df)
        return self.dataset_builder.prepare_inference(
            featured_df,
            scaler=fitted_scaler,
            feature_columns=feature_columns,
        )
