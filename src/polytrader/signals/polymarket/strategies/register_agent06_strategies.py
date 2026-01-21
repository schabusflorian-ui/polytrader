"""
Register all Agent 06 (Market Maker) strategies.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import MarketType
from polytrader.signals.polymarket.strategies.bonding_strategy import BondingStrategy
from polytrader.signals.polymarket.strategies.liquidity_farming_strategy import LiquidityFarmingStrategy
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderFlowStrategy
from polytrader.signals.polymarket.strategies.spread_capture_strategy import SpreadCaptureStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def register_agent06_strategies(registry: StrategyRegistry) -> int:
    """Register all Agent 06 (Market Maker) strategies.

    Agent 06 specializes in market making through:
    1. OrderFlow - Exploit orderbook imbalances
    2. SpreadCapture - Pure market making
    3. LiquidityFarming - Diversified liquidity provision
    4. Bonding - High-probability near-settlement plays

    Args:
        registry: Strategy registry.

    Returns:
        Number of strategies registered.
    """
    registered = 0

    try:
        # 1. Order Flow Strategy
        registry.register(
            strategy_class=OrderFlowStrategy,
            default_config={
                "use_rebate_optimization": True,
            },
            description="Order book microstructure - trades on imbalances, informed flow, and whale activity",
            tags=["orderbook", "microstructure", "flow", "market-making", "agent06"],
            categories_preferred=["crypto", "sports"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("1"),  # $1 minimum (TESTING - ultra-permissive)
            min_time_to_close_hours=2.0,
            max_time_to_close_hours=24.0,
        )
        logger.info("orderflow_strategy_registered")
        registered += 1

    except Exception as e:
        logger.error("orderflow_strategy_registration_failed", error=str(e))

    try:
        # 2. Spread Capture Strategy
        registry.register(
            strategy_class=SpreadCaptureStrategy,
            default_config={
                "min_spread_pct": 0.0005,  # 0.05% spread (TESTING - very tight)
            },
            description="Pure market making through spread capture - provides liquidity and captures bid-ask spread",
            tags=["spread", "market-making", "liquidity", "agent06"],
            categories_preferred=["crypto", "sports", "politics"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("1"),  # $1 minimum (TESTING)
            min_time_to_close_hours=0.5,  # 30 minutes (TESTING)
            max_time_to_close_hours=720.0,  # 30 days (TESTING)
        )
        logger.info("spread_capture_strategy_registered")
        registered += 1

    except Exception as e:
        logger.error("spread_capture_strategy_registration_failed", error=str(e))

    try:
        # 3. Liquidity Farming Strategy
        registry.register(
            strategy_class=LiquidityFarmingStrategy,
            default_config={
                "target_markets": 10,
                "min_volume_24h": Decimal("10000"),
            },
            description="Liquidity farming - provide liquidity across multiple markets to earn spreads",
            tags=["liquidity", "farming", "diversification", "market-making", "agent06"],
            categories_preferred=["crypto", "sports", "politics"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("100"),  # $100 minimum
            min_volume_24h=Decimal("10000"),
            min_time_to_close_hours=4.0,
            max_time_to_close_hours=168.0,  # 1 week
        )
        logger.info("liquidity_farming_strategy_registered")
        registered += 1

    except Exception as e:
        logger.error("liquidity_farming_strategy_registration_failed", error=str(e))

    try:
        # 4. Bonding Strategy
        registry.register(
            strategy_class=BondingStrategy,
            default_config={
                "min_probability": 0.65,  # 65% confidence (TESTING - lower threshold)
                "min_edge": 0.001,  # 0.1% edge (TESTING - smaller edge)
            },
            description="Bonding strategy - high-probability near-settlement plays for consistent small returns",
            tags=["bonding", "near-settlement", "low-risk", "market-making", "agent06"],
            categories_preferred=["sports", "politics", "crypto"],
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("1"),  # $1 minimum (TESTING)
            min_time_to_close_hours=0.5,  # 30 minutes (TESTING)
            max_time_to_close_hours=720.0,  # 30 days (TESTING)
        )
        logger.info("bonding_strategy_registered")
        registered += 1

    except Exception as e:
        logger.error("bonding_strategy_registration_failed", error=str(e))

    logger.info("agent06_strategies_registered", count=registered)
    return registered


if __name__ == "__main__":
    # Test registration
    registry = StrategyRegistry()
    count = register_agent06_strategies(registry)
    print(f"✅ Registered {count} strategies for Agent 06 (Market Maker)")

    # List registered strategies
    print("\nRegistered strategies:")
    for name in registry.list_all():
        metadata = registry.get(name)
        if metadata:
            print(f"  - {name}: {metadata.description}")
