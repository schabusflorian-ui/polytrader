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
    # Note: This strategy uses class attributes for thresholds, no __init__ args
    try:
        registry.register(
            strategy_class=ImbalanceReversionStrategy,
            default_config={},  # Strategy uses class attributes, not __init__ args
            description="Mean reversion strategy based on extreme orderbook imbalances",
            tags=["microstructure", "mean-reversion", "orderbook", "high-frequency"],
            min_liquidity=Decimal("1000"),  # Reduced from 5000
        )
        registered += 1
        logger.info("imbalance_reversion_strategy_registered")
    except Exception as e:
        logger.error(
            "imbalance_reversion_strategy_registration_failed",
            error=str(e),
        )
    
    # Register Informed Flow Following Strategy
    # Note: This strategy uses class attributes for thresholds, __init__ only takes optional analyzers
    try:
        registry.register(
            strategy_class=InformedFlowFollowingStrategy,
            default_config={},  # Strategy uses class attributes, __init__ only takes optional analyzers
            description="Momentum strategy following large informed order flow",
            tags=["microstructure", "momentum", "orderbook", "informed-trading"],
            min_liquidity=Decimal("1000"),  # Reduced from 5000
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
