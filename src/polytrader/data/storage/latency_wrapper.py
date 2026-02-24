"""Database query latency tracking wrapper.

Provides decorator for automatic latency tracking of repository queries.
Used to measure hot path database operations against P95 targets.
"""

from functools import wraps
from typing import Any, Callable

from polytrader.core.latency_tracker import get_latency_tracker


def track_query_latency(operation_name: str) -> Callable:
    """Decorator to track database query latency.

    Wraps repository methods to measure query execution time using
    the global LatencyTracker instance. Measurements are stored with
    component name "db_{operation_name}".

    Args:
        operation_name: Name of the database operation (e.g., "orderbook_get_latest")

    Returns:
        Decorator function that wraps the target method

    Example:
        @track_query_latency("orderbook_get_latest")
        def get_latest(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
            # ... implementation
            pass

    The decorator will create a component-level measurement named "db_orderbook_get_latest".
    This allows filtering query latency by operation type in performance analysis.
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tracker = get_latency_tracker()
            # Use measure() for standalone DB queries, not measure_component()
            # This ensures operation_name is set correctly
            with tracker.measure(f"db_{operation_name}"):
                return func(*args, **kwargs)

        return wrapper

    return decorator
