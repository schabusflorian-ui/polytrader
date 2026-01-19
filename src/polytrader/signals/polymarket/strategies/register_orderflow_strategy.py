"""
Register order flow strategy with the strategy registry.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import MarketType
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderFlowStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def register_orderflow_strategy(registry: StrategyRegistry) -> int:
    """Register order flow strategy.

    Args:
        registry: Strategy registry.

    Returns:
        Number of strategies registered.
    """
    try:
        registry.register(
            strategy_class=OrderFlowStrategy,
            default_config={
                "MIN_IMBALANCE_RATIO": 2.0,
                "MIN_INFORMED_SCORE": 0.6,
                "MIN_CONFIDENCE": 0.5,
                "MIN_NET_FLOW": 0.3,
            },
            description="Order book microstructure strategy - trades on imbalances, informed flow, and whale activity",
            tags=["orderbook", "microstructure", "flow", "high-frequency"],
            # Market preferences
            categories_preferred=["crypto", "sports"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("50000"),  # HIGH tier only
            min_time_to_close_hours=2.0,
            max_time_to_close_hours=24.0,
        )

        logger.info("orderflow_strategy_registered")
        return 1

    except Exception as e:
        logger.error("orderflow_strategy_registration_failed", error=str(e))
        return 0
