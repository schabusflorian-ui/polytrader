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
    # Params tuned 2026-03-12: politics-only (50% win rate vs 2% science).
    # Widened max_margin (0.15->0.40) — too restrictive caused 0 baseline trades.
    # Lowered edge threshold (0.05->0.03) for more signals.
    try:
        registry.register(
            strategy_class=ClearWinDetection,
            default_config={
                "max_margin": 0.40,  # Was 0.15 — too restrictive, 0 trades
                "min_probability": 0.70,  # Was 0.75 — slightly more permissive
                "min_edge_threshold": 0.03,  # Was 0.05 — lower bar for entry
                "min_liquidity": 500,
            },
            description="Clear win detection for heavily favored outcomes (politics-focused)",
            tags=["value-based", "value-hunter", "clear-win"],
            categories_preferred=["politics"],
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
    # Params tuned 2026-03-12: consistency is the #1 lever (impact 3.59),
    # lowering from 0.6->0.45 improved Sharpe significantly. Shorter lookback
    # catches faster momentum. Lower strength threshold for more signals.
    try:
        registry.register(
            strategy_class=MomentumValueStrategy,
            default_config={
                "min_momentum_strength": 0.008,  # Was 0.015 — too strict, filtered good momentum
                "min_momentum_consistency": 0.45,  # Was 0.6 — biggest lever, relaxing helps most
                "min_volume_confirmation": 1.2,
                "min_edge_threshold": 0.03,
                "min_confidence": 0.55,  # Was 0.60 — slight relaxation
                "min_liquidity": 500,
                "lookback_period": 7,  # Was 10 — shorter catches faster momentum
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
    # Params tuned 2026-03-12: 0 trades with old params. Root causes:
    # - 24h window too narrow for 60d backtests (very few markets in final day)
    # - Stability 0.7 contradicts near-expiry vol (markets are volatile at close)
    # - Compound filters (stability + trend + edge + confidence) nearly impossible to pass
    try:
        registry.register(
            strategy_class=TimeDecayValueStrategy,
            default_config={
                "max_time_to_close_hours": 72.0,  # Was 24.0 — 3 days captures more near-close markets
                "min_time_to_close_hours": 1.0,
                "min_stability_score": 0.45,  # Was 0.7 — near-close markets are volatile by nature
                "min_trend_strength": 0.01,  # Was 0.02 — lower threshold for trend detection
                "min_edge_threshold": 0.03,  # Was 0.05 — more permissive
                "min_confidence": 0.50,  # Was 0.65 — significantly relaxed
                "min_liquidity": 500,
                "lookback_period": 10,  # Was 15 — less data required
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
