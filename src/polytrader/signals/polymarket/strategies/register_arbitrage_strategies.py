"""
Register arbitrage strategies for Agent 3.

This module registers all arbitrage strategies in the StrategyRegistry
for use by the Arbitrage Specialist agent.
"""

from __future__ import annotations

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import register_strategy_from_class
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import (
    StatisticalArbitrageStrategy,
)
from polytrader.signals.polymarket.strategies.correlation_arbitrage_strategy import (
    CorrelationArbitrageStrategy,
)
from polytrader.signals.polymarket.strategies.cross_platform_arbitrage_strategy import (
    CrossPlatformArbitrageStrategy,
)
from polytrader.signals.polymarket.strategies.triangular_arbitrage_strategy import (
    TriangularArbitrageStrategy,
)

logger = get_logger(__name__)


def register_arbitrage_strategies(registry: StrategyRegistry | None = None) -> int:
    """Register all arbitrage strategies.
    
    Args:
        registry: Strategy registry (creates new if None).
    
    Returns:
        Number of strategies registered.
    """
    if registry is None:
        registry = StrategyRegistry()
    
    registered = 0
    
    # 1. Statistical Arbitrage Strategy
    try:
        register_strategy_from_class(
            registry=registry,
            strategy_class=StatisticalArbitrageStrategy,
            default_config={
                "min_deviation": 0.001,  # 0.1% minimum deviation (ULTRA-PERMISSIVE FOR TESTING!)
                "min_liquidity": 1.0,  # $1 minimum (essentially no filter)
                "max_time_to_close_hours": 87600.0,  # 10 years (no time filter)
                "min_outcomes": 2,
                "enable_dynamic_thresholds": False,  # Disable for paper trading - use base threshold only
            },
            description=(
                "Statistical arbitrage strategy that detects market inefficiencies "
                "when outcome probabilities don't sum to 1.0. Generates BUY signals "
                "when sum < 0.99 (underpriced) and SELL signals when sum > 1.01 "
                "(overpriced). Low-risk arbitrage with fast execution."
            ),
            tags=["arbitrage", "statistical", "low-risk", "agent03"],
        )
        registered += 1
        logger.info("strategy_registered", strategy="statistical_arbitrage")
    except Exception as e:
        logger.warning(
            "strategy_registration_failed",
            strategy="statistical_arbitrage",
            error=str(e),
        )
    
    # 2. Correlation Arbitrage Strategy
    try:
        register_strategy_from_class(
            registry=registry,
            strategy_class=CorrelationArbitrageStrategy,
            default_config={
                "mispricing_threshold": 0.05,  # 5% minimum mispricing
                "min_correlation": 0.3,  # Only trade corr > 0.3
                "min_liquidity": 500.0,  # Reduced from $10k
                "max_time_to_close_hours": 168.0,  # 1 week max
            },
            description=(
                "Correlation arbitrage strategy that detects mispriced correlations "
                "between related markets. Compares implied correlation (from prices) "
                "vs historical correlation to find opportunities. Requires cross-market "
                "analysis. Low-risk arbitrage with moderate hold times."
            ),
            tags=["arbitrage", "correlation", "cross-market", "agent03"],
        )
        registered += 1
        logger.info("strategy_registered", strategy="correlation_arbitrage")
    except Exception as e:
        logger.warning(
            "strategy_registration_failed",
            strategy="correlation_arbitrage",
            error=str(e),
        )
    
    # 3. Cross-Platform Arbitrage Strategy
    try:
        register_strategy_from_class(
            registry=registry,
            strategy_class=CrossPlatformArbitrageStrategy,
            default_config={
                "min_net_profit": 0.03,  # 3% minimum after costs
                "min_liquidity": 500.0,  # Reduced from $10k
                "max_position_size": 50000.0,  # $50k max position
                "max_time_to_close_hours": 168.0,  # 1 week max
            },
            description=(
                "Cross-platform arbitrage strategy that exploits price differences "
                "between Polymarket and Kalshi. Accounts for all costs (7% Kalshi fees, "
                "gas, slippage, bridge costs). Only trades when net profit > 3%. "
                "Requires external data and fast execution."
            ),
            tags=["arbitrage", "cross-platform", "kalshi", "agent03"],
        )
        registered += 1
        logger.info("strategy_registered", strategy="cross_platform_arbitrage")
    except Exception as e:
        logger.warning(
            "strategy_registration_failed",
            strategy="cross_platform_arbitrage",
            error=str(e),
        )

    # 4. Triangular Arbitrage Strategy
    try:
        register_strategy_from_class(
            registry=registry,
            strategy_class=TriangularArbitrageStrategy,
            default_config={
                "min_edge": 0.03,
                "min_liquidity": 500,  # Reduced from 5000
                "max_markets_per_cluster": 5,
                "min_confidence_for_logical": 0.8,
            },
            description=(
                "Triangular arbitrage strategy that exploits logical relationships "
                "between related markets. Requires cross-market cluster analysis."
            ),
            tags=["arbitrage", "triangular", "cross-market", "agent03"],
        )
        registered += 1
        logger.info("strategy_registered", strategy="triangular_arbitrage")
    except Exception as e:
        logger.warning(
            "strategy_registration_failed",
            strategy="triangular_arbitrage",
            error=str(e),
        )
    
    logger.info(
        "arbitrage_strategies_registered",
        total=registered,
        agent="arbitrage_specialist",
    )
    
    return registered


def main() -> None:
    """Main entry point for CLI usage."""
    from polytrader.core.logging import setup_logging
    
    setup_logging()
    
    registry = StrategyRegistry()
    count = register_arbitrage_strategies(registry)
    
    print(f"✅ Registered {count} arbitrage strategies")
    print("\nRegistered strategies:")
    for strategy_name in registry.list_all():
        info = registry.get(strategy_name)
        if info:
            print(f"  - {strategy_name} (v{info.version}): {info.description}")


if __name__ == "__main__":
    main()
