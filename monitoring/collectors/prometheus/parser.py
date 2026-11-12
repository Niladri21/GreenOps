"""GreenOps Prometheus & OpenMetrics Exposition Format Parser.

Parses Prometheus text (0.0.4) and OpenMetrics (1.0.0) exposition streams into
structured, type-safe Python models without external dependencies.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("greenops.monitoring.collectors.prometheus.parser")

# Regex to match label pairs: key="escaped_value"
LABEL_PAIR_REGEX = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)=(?:"((?:[^"\\]|\\.)*)")')


class MetricType(str, Enum):
    """Standard Prometheus and OpenMetrics metric types."""

    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    SUMMARY = "summary"
    UNTYPED = "untyped"
    INFO = "info"
    STATESET = "stateset"
    GAUGEHISTOGRAM = "gaugehistogram"


class ParsedSample(BaseModel):
    """Individual metric observation with dimensions and value."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(
        ...,
        min_length=1,
        description="Sample metric name (e.g. 'node_cpu_seconds_total').",
    )
    labels: Dict[str, str] = Field(
        default_factory=dict,
        description="Dimension label set key-value pairs.",
    )
    value: float = Field(
        ...,
        description="Numeric sample measurement (can be float, NaN, +Inf, -Inf).",
    )
    timestamp: Optional[datetime] = Field(
        default=None,
        description="Optional UTC sample observation timestamp.",
    )

    @property
    def is_nan(self) -> bool:
        """Check if measurement is NaN."""
        return math.isnan(self.value)

    @property
    def is_inf(self) -> bool:
        """Check if measurement is positive or negative infinity."""
        return math.isinf(self.value)


class ParsedMetric(BaseModel):
    """Metric family encapsulating metadata and multiple dimension samples."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(
        ...,
        min_length=1,
        description="Metric family name (e.g. 'node_cpu_seconds_total').",
    )
    type: MetricType = Field(
        default=MetricType.UNTYPED,
        description="Prometheus metric type declaration.",
    )
    help: Optional[str] = Field(
        default=None,
        description="Metric docstring or description from HELP line.",
    )
    samples: List[ParsedSample] = Field(
        default_factory=list,
        description="List of observed samples belonging to this metric family.",
    )

    def get_sample(self, **matching_labels: str) -> Optional[ParsedSample]:
        """Find first sample whose labels match the provided key-value pairs."""
        for s in self.samples:
            match = True
            for k, v in matching_labels.items():
                if s.labels.get(k) != v:
                    match = False
                    break
            if match:
                return s
        return None

    def get_matching_samples(self, **matching_labels: str) -> List[ParsedSample]:
        """Return all samples matching the provided label criteria."""
        results: List[ParsedSample] = []
        for s in self.samples:
            match = True
            for k, v in matching_labels.items():
                if s.labels.get(k) != v:
                    match = False
                    break
            if match:
                results.append(s)
        return results


def unescape_label_value(raw: str) -> str:
    """Unescape Prometheus label value escape sequences (\\\\, \\\", \\n)."""
    return raw.replace(r'\"', '"').replace(r"\\", "\\").replace(r"\n", "\n")


def parse_float_value(val_str: str) -> float:
    """Safely parse Prometheus numeric values including NaN, +Inf, -Inf, and scientific notation."""
    clean = val_str.strip().lower()
    if clean in ("nan", "+nan", "-nan"):
        return float("nan")
    if clean in ("+inf", "inf"):
        return float("inf")
    if clean == "-inf":
        return float("-inf")
    return float(val_str)


def parse_timestamp(ts_str: Optional[str]) -> Optional[datetime]:
    """Parse Prometheus timestamp into UTC datetime.

    Supports timestamps in seconds (10 digits) or milliseconds (13 digits).
    """
    if not ts_str:
        return None
    try:
        ts_float = float(ts_str.strip())
        # If timestamp is in milliseconds (greater than ~10^11), convert to seconds
        if ts_float > 1e11:
            ts_float /= 1000.0
        return datetime.fromtimestamp(ts_float, tz=timezone.utc)
    except Exception:
        return None


class PrometheusTextParser:
    """Parser for Prometheus (0.0.4) and OpenMetrics text exposition formats."""

    @classmethod
    def parse(cls, exposition_text: str) -> Dict[str, ParsedMetric]:
        """Parse exposition text into a dictionary of metric family name -> ParsedMetric.

        Args:
            exposition_text: Raw string body from /metrics scrape.

        Returns:
            Dict[str, ParsedMetric]: Map of metric names to parsed metric families.
        """
        metrics: Dict[str, ParsedMetric] = {}
        metadata: Dict[str, Dict[str, Any]] = {}
        samples_by_metric: Dict[str, List[ParsedSample]] = {}

        for raw_line in exposition_text.splitlines():
            line = raw_line.strip()
            if not line or line == "# EOF":
                continue

            # Process HELP comment: # HELP <name> <help_text>
            if line.startswith("# HELP "):
                parts = line[7:].strip().split(maxsplit=1)
                if parts:
                    metric_name = parts[0]
                    help_text = parts[1] if len(parts) > 1 else ""
                    meta = metadata.setdefault(metric_name, {})
                    meta["help"] = help_text
                continue

            # Process TYPE comment: # TYPE <name> <type>
            if line.startswith("# TYPE "):
                parts = line[7:].strip().split()
                if len(parts) >= 2:
                    metric_name = parts[0]
                    type_str = parts[1].lower()
                    meta = metadata.setdefault(metric_name, {})
                    try:
                        meta["type"] = MetricType(type_str)
                    except ValueError:
                        meta["type"] = MetricType.UNTYPED
                continue

            # Ignore generic comments
            if line.startswith("#"):
                continue

            # Parse metric sample line
            try:
                sample, base_name = cls._parse_sample_line(line)
                if sample and base_name:
                    samples_by_metric.setdefault(base_name, []).append(sample)
            except Exception as exc:
                logger.debug("Skipping unparseable Prometheus line '%s': %s", line, exc)

        # Assemble ParsedMetric families
        all_metric_names = set(metadata.keys()).union(samples_by_metric.keys())
        for name in all_metric_names:
            meta = metadata.get(name, {})
            m_type = meta.get("type", MetricType.UNTYPED)
            m_help = meta.get("help")
            samples = samples_by_metric.get(name, [])

            # Also check if base name without suffix exists in metadata (e.g. _total, _created)
            if m_type == MetricType.UNTYPED and name.endswith("_total"):
                parent_meta = metadata.get(name[:-6], {})
                if parent_meta:
                    m_type = parent_meta.get("type", m_type)
                    m_help = parent_meta.get("help", m_help)

            metrics[name] = ParsedMetric(
                name=name,
                type=m_type,
                help=m_help,
                samples=samples,
            )

        return metrics

    @classmethod
    def _parse_sample_line(cls, line: str) -> Tuple[Optional[ParsedSample], Optional[str]]:
        """Parse a single Prometheus sample line into a ParsedSample and base metric name."""
        labels: Dict[str, str] = {}
        ts_str: Optional[str] = None

        if "{" in line and "}" in line:
            brace_open = line.find("{")
            brace_close = line.rfind("}")
            name = line[:brace_open].strip()
            labels_content = line[brace_open + 1 : brace_close]
            rest = line[brace_close + 1 :].strip()

            # Parse label key-values
            for match in LABEL_PAIR_REGEX.finditer(labels_content):
                k, v = match.groups()
                labels[k] = unescape_label_value(v)
        else:
            tokens = line.split(maxsplit=1)
            name = tokens[0].strip()
            rest = tokens[1].strip() if len(tokens) > 1 else ""

        rest_tokens = rest.split()
        if not rest_tokens:
            return None, None

        val_str = rest_tokens[0]
        if len(rest_tokens) > 1:
            ts_str = rest_tokens[1]

        val = parse_float_value(val_str)
        timestamp = parse_timestamp(ts_str)

        sample = ParsedSample(
            name=name,
            labels=labels,
            value=val,
            timestamp=timestamp,
        )

        return sample, name

