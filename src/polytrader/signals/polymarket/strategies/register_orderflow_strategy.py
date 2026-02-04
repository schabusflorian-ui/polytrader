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
                "use_rebate_optimization": True,
                "max_toxicity_for_entry": 0.4,
                "toxicity_exit_threshold": 0.6,
                "min_imbalance_ratio": 2.0,
                "strong_imbalance_ratio": 3.0,
                "min_informed_score": 0.6,
                "min_signal_strength": 0.3,
                "min_confidence": 0.5,
                "max_spread_pct": 5.0,
                "target_profit_min": 0.01,
                "target_profit_max": 0.03,
                "stop_loss_pct": 0.01,
            },
            description="Order book microstructure strategy - trades on imbalances, informed flow, and whale activity",
            tags=["orderbook", "microstructure", "flow", "high-frequency"],
            # Market preferences
            categories_preferred=["crypto", "sports"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("1000"),  # Reduced from 50000 for more market coverage
            min_time_to_close_hours=2.0,
            max_time_to_close_hours=24.0,
        )

        logger.info("orderflow_strategy_registered")
        return 1

    except Exception as e:
        logger.error("orderflow_strategy_registration_failed", error=str(e))
        return 0
