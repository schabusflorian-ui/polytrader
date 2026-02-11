"""
Register Sentiment Trader Agent strategies.

This module registers all strategies for the Sentiment Trader Agent (Agent 02).

Competition tuning (maximize Sharpe, limit drawdown, alpha):
- Category filter: default blocked_categories=("sports",), allowed_categories=() (allow all except blocked).
  Contrarian works better in politics/entertainment; sports are more efficient.
- Regime filter: strategies skip TRENDING_UP/TRENDING_DOWN; down-weight HIGH_VOLATILITY.
  Regime boost: MEAN_REVERTING/CHOPPY=1.0, HIGH_VOLATILITY=0.5, else 0.8.
- Signal metadata: priority, regime, edge_estimate_for_sizing set for Kelly/efficiency-aware sizing.
- Risk controls: regime-aware stop/take-profit/max_holding (high_vol: -8%/+25%/5d; mean_reverting: -12%/+35%/7d).
- Backtest: run Agent 2 backtest with Kelly config use_efficiency_aware_sizing=True so priority scales size.
- Min trades: ensure >= 10 trades (else 50% Sharpe penalty); relax category/regime if needed.
- Overfitting: keep walk-forward overfitting_score < 1.5.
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
from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_enhanced import (
    SentimentMeanReversionEnhanced,
)
from polytrader.signals.polymarket.strategies.contrarian_strategy_enhanced import (
    ContrarianStrategyEnhanced,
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
                "min_liquidity": 500,  # Reduced from 5000
            },
            description="Trade on whale vs retail sentiment divergence",
            tags=["sentiment", "sentiment-trader", "whale-following"],
            # Market preferences
            min_liquidity=Decimal("500"),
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
                "extreme_threshold_high": 0.75,  # Lowered from 0.80 for more signals
                "extreme_threshold_low": 0.25,  # Raised from 0.20 for more signals
                "rsi_period": 14,
                "rsi_overbought": 65.0,  # Lowered from 70 for more signals
                "rsi_oversold": 35.0,  # Raised from 30 for more signals
                "require_rsi_confirmation": False,  # Disabled for paper trading
                "min_liquidity": 500,
                "lookback_bars": 30,  # Reduced from 50 for sparse data
                "use_regime_filter": False,  # Disabled for paper trading
            },
            description="Trade against sentiment extremes and market overreaction",
            tags=["sentiment", "sentiment-trader", "contrarian", "mean-reversion"],
            # Market preferences
            min_liquidity=Decimal("500"),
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
                "min_liquidity": 500,  # Reduced from 5000
            },
            description="Bollinger Bands mean reversion enhanced by sentiment divergence",
            tags=["sentiment", "sentiment-trader", "mean-reversion", "technical"],
            # Market preferences
            min_liquidity=Decimal("500"),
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
                "min_liquidity": 500,  # Reduced from 5000
            },
            description="Trade volatility mispricing based on sentiment uncertainty",
            tags=["sentiment", "sentiment-trader", "volatility", "arbitrage"],
            # Market preferences
            min_liquidity=Decimal("500"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("volatility_sentiment_strategy_registered")
    except Exception as e:
        logger.error(
            "volatility_sentiment_strategy_registration_failed",
            error=str(e),
        )

    # Register Sentiment Mean Reversion Enhanced
    try:
        registry.register(
            strategy_class=SentimentMeanReversionEnhanced,
            default_config={
                "lookback_period": 20,
                "base_std_multiplier": 1.8,
                "use_dynamic_bands": True,
                "min_z_score": 1.0,
                "require_regime_filter": True,
                "adx_threshold": 20.0,
                "require_sentiment_alignment": True,
                "min_liquidity": 500,  # Reduced from 5000
                "use_adaptive_parameters": True,
            },
            description="Bollinger Bands mean reversion enhanced with dynamic bands and regime filter",
            tags=["sentiment", "sentiment-trader", "mean-reversion", "technical", "agent02"],
            min_liquidity=Decimal("500"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("sentiment_mean_reversion_enhanced_registered")
    except Exception as e:
        logger.error(
            "sentiment_mean_reversion_enhanced_registration_failed",
            error=str(e),
        )

    # Register Contrarian Strategy Enhanced
    try:
        registry.register(
            strategy_class=ContrarianStrategyEnhanced,
            default_config={
                "base_extreme_threshold_high": 0.75,
                "base_extreme_threshold_low": 0.25,
                "use_dynamic_thresholds": True,
                "require_rsi_confirmation": False,
                "rsi_period": 14,
                "require_volume_confirmation": True,
                "min_liquidity": 500,  # Reduced from 5000
                "use_adaptive_parameters": True,
            },
            description="Trade against sentiment extremes with dynamic thresholds and volume confirmation",
            tags=["sentiment", "sentiment-trader", "contrarian", "mean-reversion", "agent02"],
            min_liquidity=Decimal("500"),
            min_volume_24h=Decimal("10000"),
        )
        registered += 1
        logger.info("contrarian_strategy_enhanced_registered")
    except Exception as e:
        logger.error(
            "contrarian_strategy_enhanced_registration_failed",
            error=str(e),
        )
    
    logger.info(
        "sentiment_trader_strategies_registered",
        count=registered,
    )
    
    return registered
