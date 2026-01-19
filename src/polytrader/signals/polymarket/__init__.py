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
# NOTE: SignalToOrderPipeline imports from strategies, which can cause circular imports
# when strategies need to import from this package. Import it directly where needed instead.
# from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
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
from polytrader.signals.polymarket.integrated_strategy_evaluator import (
    IntegratedStrategyEvaluation,
    IntegratedStrategyEvaluator,
)
from polytrader.signals.polymarket.orderbook_analyzer import (
    OrderbookAnalyzer,
    OrderbookSignals,
    InformedTradingScore,
    LiquidityEvent,
    HiddenOrderSignal,
    FlowToxicity,
)

__all__ = [
    "MarketFilter",
    "PolymarketSignalGenerator",
    "SignalEngine",
    "SignalAggregator",
    "AggregatedSignal",
    "AggregationMethod",
    # "SignalToOrderPipeline",  # Import directly to avoid circular dependency
    "StrategySelector",
    "StrategySelection",
    "StrategyPerformanceTracker",
    "StrategyPerformance",
    "MarketConditionAnalyzer",
    "MarketConditions",
    "IntegratedStrategyEvaluator",
    "IntegratedStrategyEvaluation",
    "OrderbookAnalyzer",
    "OrderbookSignals",
    "InformedTradingScore",
    "LiquidityEvent",
    "HiddenOrderSignal",
    "FlowToxicity",
]
