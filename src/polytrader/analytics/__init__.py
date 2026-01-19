"""
Analytics module for strategy performance analysis and IC calculation.
"""

from polytrader.analytics.ic_calculator import (
    ICCalculator,
    ICAnalysis,
    SignalOutcomePair,
    TradeOutcome,
)
from polytrader.analytics.rolling_ic_tracker import (
    RollingICTracker,
    ICMonitorService,
)
from polytrader.analytics.strategy_selector import (
    DynamicStrategySelector,
    StrategyStatus,
)
from polytrader.analytics.weight_allocator import (
    StrategyWeightAllocator,
)
from polytrader.analytics.backtest_ic_analyzer import (
    BacktestICAnalyzer,
)
from polytrader.analytics.category_config import (
    CategoryICConfig,
    get_category_config,
    list_available_categories,
    get_category_summary,
)

__all__ = [
    # IC Calculator
    "ICCalculator",
    "ICAnalysis",
    "SignalOutcomePair",
    "TradeOutcome",
    
    # Rolling IC
    "RollingICTracker",
    "ICMonitorService",
    
    # Strategy Selection
    "DynamicStrategySelector",
    "StrategyStatus",
    
    # Weight Allocation
    "StrategyWeightAllocator",
    
    # Backtest Integration
    "BacktestICAnalyzer",
    
    # Category Configuration
    "CategoryICConfig",
    "get_category_config",
    "list_available_categories",
    "get_category_summary",
]
