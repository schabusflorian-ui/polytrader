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
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import (
    MeanReversionValueStrategy,
)
from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
    MomentumValueStrategy,
)
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import (
    TimeDecayValueStrategy,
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
                "min_liquidity": 500,  # Reduced from 10000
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
                "min_liquidity": 500,  # Reduced from 10000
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

    # Register Mean Reversion Value Strategy
    # Params optimized via grid search + walk-forward validation (2026-03-09)
    # Holdout Sharpe: +0.16, overfitting score: 0.27, recommendation: PROMOTE
    # See reports/optimization/mean_reversion_value_strategy.json
    try:
        registry.register(
            strategy_class=MeanReversionValueStrategy,
            default_config={
                "min_deviation_zscore": 1.5,
                "max_volume_spike": 2.5,
                "mean_reversion_pct": 0.9,  # Optimized: was 0.8, higher reversion target
                "min_edge_threshold": 3.0,  # Optimized: was 0.03, percent form (3.0 = 3%)
                "min_confidence": 0.60,
                "min_liquidity": 500,
                "lookback_period": 10,
            },
            description="Mean reversion value strategy - fade overreactions",
            tags=["value-based", "value-hunter", "mean-reversion", "agent01"],
        )
        registered += 1
        logger.info("mean_reversion_value_strategy_registered")
    except Exception as e:
        logger.error(
            "mean_reversion_value_strategy_registration_failed",
            error=str(e),
        )

    # Register Momentum Value Strategy
    try:
        registry.register(
            strategy_class=MomentumValueStrategy,
            default_config={
                "min_momentum_strength": 0.015,  # Lowered from 0.02 for more signals
                "min_momentum_consistency": 0.6,  # Lowered from 0.7 for more signals
                "min_volume_confirmation": 1.2,  # Lowered from 1.5 for more signals
                "min_edge_threshold": 0.03,  # Lowered from 0.05 for more signals
                "min_confidence": 0.60,  # Lowered from 0.65 for more signals
                "min_liquidity": 500,
                "lookback_period": 10,  # Increased from 5 for stability
            },
            description="Momentum value strategy - ride the trend with positive expected value",
            tags=["value-based", "value-hunter", "momentum", "agent01"],
        )
        registered += 1
        logger.info("momentum_value_strategy_registered")
    except Exception as e:
        logger.error(
            "momentum_value_strategy_registration_failed",
            error=str(e),
        )

    # Register Time Decay Value Strategy
    try:
        registry.register(
            strategy_class=TimeDecayValueStrategy,
            default_config={
                "max_time_to_close_hours": 24.0,
                "min_time_to_close_hours": 1.0,
                "min_stability_score": 0.7,
                "min_trend_strength": 0.02,
                "min_edge_threshold": 0.05,
                "min_confidence": 0.65,
                "min_liquidity": 500,  # Reduced from 10000
                "lookback_period": 15,
            },
            description="Time decay value strategy - exploit uncertainty reduction near expiry",
            tags=["value-based", "value-hunter", "time-decay", "agent01"],
        )
        registered += 1
        logger.info("time_decay_value_strategy_registered")
    except Exception as e:
        logger.error(
            "time_decay_value_strategy_registration_failed",
            error=str(e),
        )
    
    logger.info(
        "value_hunter_strategies_registered",
        count=registered,
    )
    
    return registered
