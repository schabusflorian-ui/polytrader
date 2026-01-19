"""
Register Value Hunter Agent strategies.

This module registers all strategies for the Value Hunter Agent.
"""

from __future__ import annotations

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.value_based_market_selection import (
    ValueBasedMarketSelection,
)
from polytrader.signals.polymarket.strategies.clear_win_detection import (
    ClearWinDetection,
)

logger = get_logger(__name__)


def register_value_hunter_strategies(registry: StrategyRegistry) -> int:
    """Register all Value Hunter Agent strategies.
    
    Args:
        registry: StrategyRegistry to register strategies in.
    
    Returns:
        Number of strategies registered.
    """
    registered = 0
    
    # Register Value-Based Market Selection
    try:
        registry.register(
            strategy_class=ValueBasedMarketSelection,
            default_config={
                "margin_of_safety": 0.2,
                "min_edge_threshold": 0.05,
                "min_confidence": 0.7,
                "min_liquidity": 10000,
                "lookback_period": 20,
            },
            description="Value-based market selection identifying mispriced markets",
            tags=["value-based", "value-hunter", "fundamental"],
        )
        registered += 1
        logger.info("value_based_market_selection_registered")
    except Exception as e:
        logger.error(
            "value_based_market_selection_registration_failed",
            error=str(e),
        )
    
    # Register Clear Win Detection
    try:
        registry.register(
            strategy_class=ClearWinDetection,
            default_config={
                "max_margin": 0.15,
                "min_probability": 0.75,
                "min_edge_threshold": 0.05,
                "min_liquidity": 10000,
            },
            description="Clear win detection for heavily favored outcomes",
            tags=["value-based", "value-hunter", "clear-win"],
        )
        registered += 1
        logger.info("clear_win_detection_registered")
    except Exception as e:
        logger.error(
            "clear_win_detection_registration_failed",
            error=str(e),
        )
    
    logger.info(
        "value_hunter_strategies_registered",
        count=registered,
    )
    
    return registered
