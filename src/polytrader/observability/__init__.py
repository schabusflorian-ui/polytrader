"""
Observability module for Polytrader.

Provides distributed tracing, metrics, alerting, and market regime monitoring.
"""

from polytrader.observability.alerts import AlertManager, get_alert_manager
from polytrader.observability.market_regime_monitor import (
    MarketRegimeMonitor,
    RegimeChange,
)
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
from polytrader.observability.trading_metrics import (
    record_trading_cycle_complete,
    record_error,
    record_api_request,
    record_signal,
    record_order,
    record_pnl,
    record_circuit_breaker_state,
    record_cache_access,
    record_data_collection,
    update_database_pool_utilization,
    record_latency,
)
from polytrader.observability.skip_metrics import (
    record_skip,
    record_processed,
    record_execution_validator_rejection,
    record_correlation_monitor_skip,
    record_market_filter_rejection,
    record_realtime_ingestion_skip,
    record_entry_timing_skip,
    record_orderbook_streaming_skip,
    get_skip_summary,
    log_skip_summary,
)

__all__ = [
    "AlertManager",
    "get_alert_manager",
    "MarketRegimeMonitor",
    "RegimeChange",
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
    # Trading metrics helpers
    "record_trading_cycle_complete",
    "record_error",
    "record_api_request",
    "record_signal",
    "record_order",
    "record_pnl",
    "record_circuit_breaker_state",
    "record_cache_access",
    "record_data_collection",
    "update_database_pool_utilization",
    "record_latency",
    # Skip metrics helpers
    "record_skip",
    "record_processed",
    "record_execution_validator_rejection",
    "record_correlation_monitor_skip",
    "record_market_filter_rejection",
    "record_realtime_ingestion_skip",
    "record_entry_timing_skip",
    "record_orderbook_streaming_skip",
    "get_skip_summary",
    "log_skip_summary",
]
