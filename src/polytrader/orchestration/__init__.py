"""
Orchestration layer for Polytrader.

Coordinates the main trading loop, scheduled tasks, events, and lifecycle management.
"""

from polytrader.orchestration.events import EventBus, EventType
from polytrader.orchestration.lifecycle import LifecycleManager
from polytrader.orchestration.scheduler import TaskScheduler
# TradingOrchestrator loaded lazily via __getattr__ to avoid circular import

__all__ = [
    "EventBus",
    "EventType",
    "LifecycleManager",
    "TaskScheduler",
    "TradingOrchestrator",
]


def __getattr__(name: str):
    """Lazy attribute access for components that trigger heavy imports."""
    if name == "TradingOrchestrator":
        from polytrader.orchestration.trading_loop import TradingOrchestrator
        return TradingOrchestrator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
