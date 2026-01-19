"""
Observability module for Polytrader.

Provides distributed tracing, metrics, and alerting capabilities.
"""

from polytrader.observability.alerts import AlertManager, get_alert_manager
from polytrader.observability.metrics import (
    get_counter,
    get_gauge,
    get_histogram,
    get_metrics_registry,
    Counter,
    Gauge,
    Histogram,
    MetricsRegistry,
)
from polytrader.observability.tracing import setup_tracing, get_tracer

__all__ = [
    "AlertManager",
    "get_alert_manager",
    "setup_tracing",
    "get_tracer",
    "get_counter",
    "get_gauge",
    "get_histogram",
    "get_metrics_registry",
    "Counter",
    "Gauge",
    "Histogram",
    "MetricsRegistry",
]
