"""
Metrics collection for Prometheus.

Provides thread-safe metrics collection that can be exported via /api/metrics endpoint.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class MetricValue:
    """Single metric value with labels."""

    value: float
    labels: dict[str, str] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class Counter:
    """Thread-safe counter metric."""

    def __init__(self, name: str, description: str = ""):
        """Initialize counter.

        Args:
            name: Metric name.
            description: Metric description.
        """
        self.name = name
        self.description = description
        self._value: dict[tuple, float] = defaultdict(float)
        self._lock = threading.Lock()

    def inc(self, value: float = 1.0, labels: Optional[dict[str, str]] = None) -> None:
        """Increment counter.

        Args:
            value: Value to increment by.
            labels: Optional labels.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            self._value[key] += value

    def get(self, labels: Optional[dict[str, str]] = None) -> float:
        """Get current value.

        Args:
            labels: Optional labels.

        Returns:
            Current counter value.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            return self._value.get(key, 0.0)

    def get_all(self) -> dict[tuple, float]:
        """Get all values.

        Returns:
            Dictionary of label tuples to values.
        """
        with self._lock:
            return self._value.copy()


class Gauge:
    """Thread-safe gauge metric."""

    def __init__(self, name: str, description: str = ""):
        """Initialize gauge.

        Args:
            name: Metric name.
            description: Metric description.
        """
        self.name = name
        self.description = description
        self._value: dict[tuple, float] = defaultdict(float)
        self._lock = threading.Lock()

    def set(self, value: float, labels: Optional[dict[str, str]] = None) -> None:
        """Set gauge value.

        Args:
            value: Value to set.
            labels: Optional labels.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            self._value[key] = value

    def inc(self, value: float = 1.0, labels: Optional[dict[str, str]] = None) -> None:
        """Increment gauge.

        Args:
            value: Value to increment by.
            labels: Optional labels.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            self._value[key] = self._value.get(key, 0.0) + value

    def dec(self, value: float = 1.0, labels: Optional[dict[str, str]] = None) -> None:
        """Decrement gauge.

        Args:
            value: Value to decrement by.
            labels: Optional labels.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            self._value[key] = self._value.get(key, 0.0) - value

    def get(self, labels: Optional[dict[str, str]] = None) -> float:
        """Get current value.

        Args:
            labels: Optional labels.

        Returns:
            Current gauge value.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            return self._value.get(key, 0.0)

    def get_all(self) -> dict[tuple, float]:
        """Get all values.

        Returns:
            Dictionary of label tuples to values.
        """
        with self._lock:
            return self._value.copy()


@dataclass
class HistogramBucket:
    """Histogram bucket."""

    count: float = 0.0
    sum: float = 0.0


class Histogram:
    """Thread-safe histogram metric."""

    def __init__(self, name: str, description: str = "", buckets: Optional[list[float]] = None):
        """Initialize histogram.

        Args:
            name: Metric name.
            description: Metric description.
            buckets: Optional bucket boundaries (default: exponential buckets).
        """
        self.name = name
        self.description = description
        self.buckets = buckets or [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
        self._buckets: dict[tuple, dict[float, HistogramBucket]] = defaultdict(
            lambda: {b: HistogramBucket() for b in self.buckets + [float("inf")]}
        )
        self._count: dict[tuple, float] = defaultdict(float)
        self._sum: dict[tuple, float] = defaultdict(float)
        self._lock = threading.Lock()

    def observe(self, value: float, labels: Optional[dict[str, str]] = None) -> None:
        """Observe a value.

        Args:
            value: Value to observe.
            labels: Optional labels.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            self._count[key] += 1.0
            self._sum[key] += value

            # Update buckets
            for bucket in self.buckets + [float("inf")]:
                if value <= bucket:
                    self._buckets[key][bucket].count += 1.0
                    self._buckets[key][bucket].sum += value

    def get_count(self, labels: Optional[dict[str, str]] = None) -> float:
        """Get observation count.

        Args:
            labels: Optional labels.

        Returns:
            Observation count.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            return self._count.get(key, 0.0)

    def get_sum(self, labels: Optional[dict[str, str]] = None) -> float:
        """Get sum of observations.

        Args:
            labels: Optional labels.

        Returns:
            Sum of observations.
        """
        with self._lock:
            key = tuple(sorted((labels or {}).items()))
            return self._sum.get(key, 0.0)

    def get_all(self) -> dict[tuple, dict]:
        """Get all histogram data.

        Returns:
            Dictionary of label tuples to histogram data.
        """
        with self._lock:
            return {
                key: {
                    "count": self._count.get(key, 0.0),
                    "sum": self._sum.get(key, 0.0),
                    "buckets": {b: {"count": bucket.count, "sum": bucket.sum} for b, bucket in buckets.items()},
                }
                for key, buckets in self._buckets.items()
            }


class MetricsRegistry:
    """Global metrics registry."""

    def __init__(self):
        """Initialize registry."""
        self._counters: dict[str, Counter] = {}
        self._gauges: dict[str, Gauge] = {}
        self._histograms: dict[str, Histogram] = {}
        self._lock = threading.Lock()

    def counter(self, name: str, description: str = "") -> Counter:
        """Get or create counter.

        Args:
            name: Metric name.
            description: Metric description.

        Returns:
            Counter instance.
        """
        with self._lock:
            if name not in self._counters:
                self._counters[name] = Counter(name, description)
            return self._counters[name]

    def gauge(self, name: str, description: str = "") -> Gauge:
        """Get or create gauge.

        Args:
            name: Metric name.
            description: Metric description.

        Returns:
            Gauge instance.
        """
        with self._lock:
            if name not in self._gauges:
                self._gauges[name] = Gauge(name, description)
            return self._gauges[name]

    def histogram(self, name: str, description: str = "", buckets: Optional[list[float]] = None) -> Histogram:
        """Get or create histogram.

        Args:
            name: Metric name.
            description: Metric description.
            buckets: Optional bucket boundaries.

        Returns:
            Histogram instance.
        """
        with self._lock:
            if name not in self._histograms:
                self._histograms[name] = Histogram(name, description, buckets)
            return self._histograms[name]

    def get_all_metrics(self) -> dict:
        """Get all metrics.

        Returns:
            Dictionary with counters, gauges, and histograms.
        """
        with self._lock:
            return {
                "counters": self._counters.copy(),
                "gauges": self._gauges.copy(),
                "histograms": self._histograms.copy(),
            }

    def format_prometheus(self) -> str:
        """Format all metrics in Prometheus format.

        Returns:
            Prometheus-formatted metrics string.
        """
        lines = []

        # Format counters
        for name, counter in self._counters.items():
            if counter.description:
                lines.append(f"# HELP {name} {counter.description}")
            lines.append(f"# TYPE {name} counter")
            for labels_tuple, value in counter.get_all().items():
                labels = dict(labels_tuple)
                if labels:
                    label_str = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
                    lines.append(f'{name}{{{label_str}}} {value}')
                else:
                    lines.append(f"{name} {value}")

        # Format gauges
        for name, gauge in self._gauges.items():
            if gauge.description:
                lines.append(f"# HELP {name} {gauge.description}")
            lines.append(f"# TYPE {name} gauge")
            for labels_tuple, value in gauge.get_all().items():
                labels = dict(labels_tuple)
                if labels:
                    label_str = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
                    lines.append(f'{name}{{{label_str}}} {value}')
                else:
                    lines.append(f"{name} {value}")

        # Format histograms
        for name, histogram in self._histograms.items():
            if histogram.description:
                lines.append(f"# HELP {name} {histogram.description}")
            lines.append(f"# TYPE {name} histogram")
            for labels_tuple, data in histogram.get_all().items():
                labels = dict(labels_tuple)
                label_str = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items())) if labels else ""
                label_prefix = f"{{{label_str}}}" if label_str else ""

                # Bucket values
                for bucket, bucket_data in data["buckets"].items():
                    if bucket == float("inf"):
                        bucket_str = "+Inf"
                    else:
                        bucket_str = str(bucket)
                    if label_str:
                        lines.append(f'{name}_bucket{{{label_str},le="{bucket_str}"}} {bucket_data["count"]}')
                    else:
                        lines.append(f'{name}_bucket{{le="{bucket_str}"}} {bucket_data["count"]}')

                # Count and sum
                if label_str:
                    lines.append(f'{name}_count{{{label_str}}} {data["count"]}')
                    lines.append(f'{name}_sum{{{label_str}}} {data["sum"]}')
                else:
                    lines.append(f'{name}_count {data["count"]}')
                    lines.append(f'{name}_sum {data["sum"]}')

        return "\n".join(lines) + "\n"


# Global registry instance
_global_registry: Optional[MetricsRegistry] = None


def get_metrics_registry() -> MetricsRegistry:
    """Get global metrics registry.

    Returns:
        Global MetricsRegistry instance.
    """
    global _global_registry
    if _global_registry is None:
        _global_registry = MetricsRegistry()
    return _global_registry


def get_counter(name: str, description: str = "") -> Counter:
    """Get or create counter.

    Args:
        name: Metric name.
        description: Metric description.

    Returns:
        Counter instance.
    """
    return get_metrics_registry().counter(name, description)


def get_gauge(name: str, description: str = "") -> Gauge:
    """Get or create gauge.

    Args:
        name: Metric name.
        description: Metric description.

    Returns:
        Gauge instance.
    """
    return get_metrics_registry().gauge(name, description)


def get_histogram(name: str, description: str = "", buckets: Optional[list[float]] = None) -> Histogram:
    """Get or create histogram.

    Args:
        name: Metric name.
        description: Metric description.
        buckets: Optional bucket boundaries.

    Returns:
        Histogram instance.
    """
    return get_metrics_registry().histogram(name, description, buckets)
