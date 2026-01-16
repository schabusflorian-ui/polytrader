"""
Polymarket-specific signal generation.

Signal generation strategies for prediction markets:
- Price trend analysis
- Probability shift detection
- Arbitrage detection
- Time decay analysis
- Flexible strategy framework
- Meta-strategy for strategy selection
"""

from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator
from polytrader.signals.polymarket.signal_aggregator import (
    AggregatedSignal,
    AggregationMethod,
    SignalAggregator,
)
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformance,
    StrategyPerformanceTracker,
)
from polytrader.signals.polymarket.strategy_selector import (
    StrategySelection,
    StrategySelector,
)
from polytrader.signals.polymarket.market_conditions import (
    MarketConditionAnalyzer,
    MarketConditions,
)

__all__ = [
    "MarketFilter",
    "PolymarketSignalGenerator",
    "SignalEngine",
    "SignalAggregator",
    "AggregatedSignal",
    "AggregationMethod",
    "SignalToOrderPipeline",
    "StrategySelector",
    "StrategySelection",
    "StrategyPerformanceTracker",
    "StrategyPerformance",
    "MarketConditionAnalyzer",
    "MarketConditions",
]
