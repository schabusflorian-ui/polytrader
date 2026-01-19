"""
Helper functions for instrumenting trading operations with OpenTelemetry.
"""

from polytrader.observability.tracing import get_tracer

tracer = get_tracer(__name__)


def trace_strategy_execution(strategy_name: str, market_id: str):
    """Context manager for tracing strategy execution.
    
    Usage:
        with trace_strategy_execution("my_strategy", "market_123"):
            # strategy code
    """
    span = tracer.start_span("strategy.execute")
    span.set_attribute("strategy.name", strategy_name)
    span.set_attribute("market.id", market_id)
    return span


def trace_signal_generation(operation_name: str = "signal.generate"):
    """Context manager for tracing signal generation.
    
    Usage:
        with trace_signal_generation() as span:
            span.set_attribute("market.id", market_id)
            # signal generation code
    """
    span = tracer.start_span(operation_name)
    return span


def trace_order_execution(order_id: str, market_id: str):
    """Context manager for tracing order execution.
    
    Usage:
        with trace_order_execution("order_123", "market_123") as span:
            # order execution code
    """
    span = tracer.start_span("order.execute")
    span.set_attribute("order.id", order_id)
    span.set_attribute("market.id", market_id)
    return span
