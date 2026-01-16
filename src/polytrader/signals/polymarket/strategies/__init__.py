"""
Strategy framework for Polymarket trading strategies.

Provides base interfaces and models for implementing pluggable trading strategies.
"""

from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

__all__ = [
    "BaseStrategy",
    "MarketData",
    "StrategyContext",
    "StrategyResult",
    "StrategyRegistry",
]
