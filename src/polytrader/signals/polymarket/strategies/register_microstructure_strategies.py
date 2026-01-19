"""
Register Microstructure Agent strategies.

This module registers all strategies for Agent 15: Microstructure & Strategy Enhancement.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.microstructure_strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy,
)

logger = get_logger(__name__)


def register_microstructure_strategies(registry: StrategyRegistry) -> int:
    """Register all Microstructure Agent strategies.
    
    Args:
        registry: StrategyRegistry to register strategies in.
    
    Returns:
        Number of strategies registered.
    """
    registered = 0
    
    # Register Imbalance Reversion Strategy
    try:
        registry.register(
            strategy_class=ImbalanceReversionStrategy,
            default_config={
                "extreme_imbalance_ratio": 3.0,
                "normalize_imbalance_ratio": 1.2,
                "min_spread_pct": 0.01,
                "max_spread_pct": 0.10,
                "min_depth_ratio": 2.0,
                "min_liquidity": 5000.0,
                "min_confidence": 0.6,
                "volume_spike_threshold": 2.0,
            },
            description="Mean reversion strategy based on extreme orderbook imbalances",
            tags=["microstructure", "mean-reversion", "orderbook", "high-frequency"],
            min_liquidity=Decimal("5000"),
        )
        registered += 1
        logger.info("imbalance_reversion_strategy_registered")
    except Exception as e:
        logger.error(
            "imbalance_reversion_strategy_registration_failed",
            error=str(e),
        )
    
    # Register Informed Flow Following Strategy
    try:
        registry.register(
            strategy_class=InformedFlowFollowingStrategy,
            default_config={
                "min_trade_size": 1000.0,
                "aggressive_threshold": 0.7,
                "hidden_order_threshold": 0.3,
                "flow_toxicity_threshold": 0.6,
                "min_confidence": 0.6,
                "volume_spike_threshold": 2.0,
                "min_liquidity": 5000.0,
            },
            description="Momentum strategy following large informed order flow",
            tags=["microstructure", "momentum", "orderbook", "informed-trading"],
            min_liquidity=Decimal("5000"),
        )
        registered += 1
        logger.info("informed_flow_following_strategy_registered")
    except Exception as e:
        logger.error(
            "informed_flow_following_strategy_registration_failed",
            error=str(e),
        )
    
    logger.info(
        "microstructure_strategies_registered",
        count=registered,
    )
    
    return registered
