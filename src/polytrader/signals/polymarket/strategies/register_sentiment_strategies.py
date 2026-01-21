"""
Register Sentiment Trader Agent strategies.

This module registers all strategies for the Sentiment Trader Agent (Agent 02).
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import (
    SentimentDivergenceStrategy,
)
from polytrader.signals.polymarket.strategies.contrarian_strategy import (
    ContrarianStrategy,
)
from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_strategy import (
    SentimentMeanReversionStrategy,
)
from polytrader.signals.polymarket.strategies.volatility_sentiment_strategy import (
    VolatilitySentimentStrategy,
)

logger = get_logger(__name__)


def register_sentiment_strategies(registry: StrategyRegistry) -> int:
    """Register all Sentiment Trader Agent strategies.
    
    Args:
        registry: StrategyRegistry to register strategies in.
    
    Returns:
        Number of strategies registered.
    """
    registered = 0
    
    # Register Sentiment Divergence Strategy
    try:
        registry.register(
            strategy_class=SentimentDivergenceStrategy,
            default_config={
                "divergence_threshold": 0.3,
                "min_confidence": 0.7,
                "lookback_hours": 24,
                "use_sentiment_engine": False,
                "use_orderbook_confirmation": True,
                "min_liquidity": 5000,
            },
            description="Trade on whale vs retail sentiment divergence",
            tags=["sentiment", "sentiment-trader", "whale-following"],
            # Market preferences
            min_liquidity=Decimal("5000"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("sentiment_divergence_strategy_registered")
    except Exception as e:
        logger.error(
            "sentiment_divergence_strategy_registration_failed",
            error=str(e),
        )
    
    # Register Contrarian Reversal Strategy
    try:
        registry.register(
            strategy_class=ContrarianStrategy,
            default_config={
                "extreme_threshold_high": 0.80,
                "extreme_threshold_low": 0.20,
                "rsi_period": 14,
                "rsi_overbought": 70.0,
                "rsi_oversold": 30.0,
                "require_rsi_confirmation": True,
                "min_liquidity": 5000,
                "lookback_bars": 50,
            },
            description="Trade against sentiment extremes and market overreaction",
            tags=["sentiment", "sentiment-trader", "contrarian", "mean-reversion"],
            # Market preferences
            min_liquidity=Decimal("5000"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("contrarian_strategy_registered")
    except Exception as e:
        logger.error(
            "contrarian_strategy_registration_failed",
            error=str(e),
        )
    
    # Register Sentiment Mean Reversion Strategy
    try:
        registry.register(
            strategy_class=SentimentMeanReversionStrategy,
            default_config={
                "lookback_period": 20,
                "std_multiplier": 2.0,
                "min_z_score": 1.5,
                "min_sentiment_divergence": 0.2,
                "require_sentiment_alignment": True,
                "use_orderbook_pressure": True,
                "min_liquidity": 5000,
            },
            description="Bollinger Bands mean reversion enhanced by sentiment divergence",
            tags=["sentiment", "sentiment-trader", "mean-reversion", "technical"],
            # Market preferences
            min_liquidity=Decimal("5000"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("sentiment_mean_reversion_strategy_registered")
    except Exception as e:
        logger.error(
            "sentiment_mean_reversion_strategy_registration_failed",
            error=str(e),
        )
    
    # Register Volatility-Sentiment Strategy
    try:
        registry.register(
            strategy_class=VolatilitySentimentStrategy,
            default_config={
                "min_vol_divergence": 0.3,
                "historical_vol_period": 20,
                "spread_threshold_tight": 0.02,
                "spread_threshold_wide": 0.10,
                "sentiment_uncertainty_threshold": 0.3,
                "min_liquidity": 5000,
            },
            description="Trade volatility mispricing based on sentiment uncertainty",
            tags=["sentiment", "sentiment-trader", "volatility", "arbitrage"],
            # Market preferences
            min_liquidity=Decimal("5000"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("volatility_sentiment_strategy_registered")
    except Exception as e:
        logger.error(
            "volatility_sentiment_strategy_registration_failed",
            error=str(e),
        )
    
    logger.info(
        "sentiment_trader_strategies_registered",
        count=registered,
    )
    
    return registered
