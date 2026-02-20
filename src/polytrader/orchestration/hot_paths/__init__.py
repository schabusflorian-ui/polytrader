"""
Hot paths for latency-critical trading operations.

This module contains isolated, performance-optimized code paths for:
- Arbitrage detection and execution
- Signal generation and order execution

These components use dedicated resources (executors, caches, DB sessions)
to minimize latency and avoid blocking by scheduled tasks.
"""

from polytrader.orchestration.hot_paths.arbitrage_handler import ArbitrageHandler
from polytrader.orchestration.hot_paths.signal_pipeline import SignalPipeline

__all__ = [
    "ArbitrageHandler",
    "SignalPipeline",
]
