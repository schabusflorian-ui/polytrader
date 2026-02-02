"""
Register Agent 07 (Market Efficiency) strategies.

Registers the Market Efficiency strategy: targets inefficient markets,
avoids bot-dominated markets, adaptive mean reversion, priority-based sizing.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import MarketType
from polytrader.signals.polymarket.strategies.market_efficiency_strategy import (
    MarketEfficiencyStrategy,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def register_agent07_strategies(registry: StrategyRegistry) -> int:
    """Register all Agent 07 (Market Efficiency) strategies.

    Agent 07 focuses on trading in inefficient markets while avoiding
    bot-dominated markets. Uses adaptive mean reversion, volatility/time-decay
    filters, multi-horizon alignment, and priority-based sizing.

    Args:
        registry: Strategy registry to register in.

    Returns:
        Number of strategies registered.
    """
    registered = 0

    try:
        registry.register(
            strategy_class=MarketEfficiencyStrategy,
            default_config={
                "efficiency_threshold": 0.50,
                "min_priority": 0.65,
                "min_bars": 40,
                "horizons": (10, 20, 40),
                "horizon_weights": (0.2, 0.5, 0.3),
                "min_horizons_agree": None,
                "min_edge_ratio": 1.5,
                "min_time_to_close_hours": 24.0,
                "max_time_to_close_hours": 96.0,
                "max_hold_hours": 72.0,
                "use_volatility_filter": True,
                "high_vol_threshold": 0.15,
                "high_vol_hard_cap": 0.25,
                "high_vol_confidence_scale": 0.7,
                "use_orderbook_in_inefficient": True,
                "adaptive_threshold_min_pct": 0.025,
                "adaptive_threshold_max_pct": 0.10,
                "use_stable_regime": True,
                "min_confirmation_minutes": 15.0,
                "min_consecutive_regime_runs": 3,
                "min_opportunity_seconds": 10.0,
                "regime_size_multiplier_semi": 0.65,
            },
            description="Agent 07: Market efficiency - edge concentration, 24-96h window, vol cap, regime sizing",
            tags=["market-efficiency", "efficiency", "agent07", "mean-reversion"],
            categories_preferred=None,
            categories_excluded=None,
            market_types_preferred=[MarketType.BINARY],
            min_volume_24h=Decimal("1000"),
            min_liquidity=Decimal("5000"),
            min_time_to_close_hours=24.0,
            max_time_to_close_hours=96.0,
        )
        registered += 1
        logger.info("market_efficiency_strategy_registered")
    except Exception as e:
        logger.error(
            "market_efficiency_strategy_registration_failed",
            error=str(e),
        )

    logger.info("agent07_strategies_registered", count=registered)
    return registered


if __name__ == "__main__":
    registry = StrategyRegistry()
    count = register_agent07_strategies(registry)
    print(f"Registered {count} strategies for Agent 07 (Market Efficiency)")
    for name in registry.list_all():
        meta = registry.get(name)
        if meta:
            print(f"  - {name}: {meta.description}")
