"""
Register Agent 04 (Information Edge) Strategies.

Registers all information-based strategies for Agent 4:
1. Information Asymmetry Detection
2. Whale Following
3. Information Flow Analysis
4. Predictive Order Flow
5. Enhanced Whale Following
6. Insider Signal Strategy (fresh wallet detection)
"""

from __future__ import annotations

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.information_asymmetry_strategy import (
    InformationAsymmetryStrategy,
)
from polytrader.signals.polymarket.strategies.whale_following_strategy import (
    WhaleFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.information_flow_strategy import (
    InformationFlowStrategy,
)
from polytrader.signals.polymarket.strategies.predictive_orderflow_strategy import (
    PredictiveOrderFlowStrategy,
)
from polytrader.signals.polymarket.strategies.whale_following_enhanced import (
    EnhancedWhaleFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.insider_signal_strategy import (
    InsiderSignalStrategy,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def register_agent04_strategies(registry: StrategyRegistry) -> int:
    """Register all Agent 04 (Information Edge) strategies.
    
    Args:
        registry: Strategy registry to register in.
    
    Returns:
        Number of strategies registered.
    """
    registered_count = 0
    
    # 1. Information Asymmetry Detection
    try:
        registry.register(
            InformationAsymmetryStrategy,
            default_config={
                "min_whale_count": 3,
                "min_whale_position": 10000.0,
                "divergence_threshold": 0.07,
                "min_quality_factor": 0.55,
                "min_smart_money_factor": 0.6,
                "confidence_multiplier": 1.3,
            },
            description="Detect information before it's priced in by analyzing smart money positioning",
            tags=["information", "whale", "asymmetry", "agent04"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="information_asymmetry",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="information_asymmetry",
            error=str(e),
        )
    
    # 2. Enhanced Whale Following
    try:
        registry.register(
            WhaleFollowingStrategy,
            default_config={
                "min_whale_win_rate": 0.60,
                "min_whale_volume": 50000.0,
                "whale_consensus_count": 2,
                "min_composite_score": 0.7,
                "min_whale_activity": 0.5,
                "min_smart_money": 0.6,
                "confidence_multiplier": 1.2,
            },
            description="Follow high-performing whale traders into high-quality markets",
            tags=["whale", "following", "smart-money", "agent04"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="whale_following",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="whale_following",
            error=str(e),
        )
    
    # 3. Information Flow Analysis
    try:
        registry.register(
            InformationFlowStrategy,
            default_config={
                "cascade_trader_threshold": 5,
                "cascade_time_window_minutes": 30,
                "min_leader_win_rate": 0.55,
                "min_flow_acceleration": 0.2,
                "min_momentum_factor": 0.6,
                "confidence_multiplier": 1.4,
            },
            description="Detect and trade information cascades through trader networks",
            tags=["information", "cascade", "network", "momentum", "agent04"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="information_flow",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="information_flow",
            error=str(e),
        )
    
    # 4. Predictive Order Flow
    try:
        registry.register(
            PredictiveOrderFlowStrategy,
            default_config={
                "min_whale_flow_imbalance": 0.3,
                "min_informed_score": 0.6,
                "min_price_impact_pct": 0.02,
                "max_spread_pct": 5.0,
                "min_orderbook_alignment": 0.5,
                "confidence_multiplier": 1.25,
            },
            description="Predict prices from informed order flow and microstructure signals",
            tags=["orderflow", "whale", "microstructure", "agent04"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="predictive_orderflow",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="predictive_orderflow",
            error=str(e),
        )

    # 5. Enhanced Whale Following
    try:
        registry.register(
            EnhancedWhaleFollowingStrategy,
            default_config={
                "min_whale_quality": 0.40,
                "min_whale_count": 2,
                "base_position_size": 0.05,
                "max_position_size": 0.10,
                "fractional_kelly": 0.25,
                "enable_smart_timing": True,
                "enable_adaptive_sizing": True,
            },
            description="Follow high-performing whale traders with quality scoring and adaptive sizing",
            tags=["whale", "following", "smart-money", "agent04", "enhanced"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="enhanced_whale_following",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="enhanced_whale_following",
            error=str(e),
        )
    
    # 6. Insider Signal Strategy (Fresh Wallet Detection)
    try:
        registry.register(
            InsiderSignalStrategy,
            default_config={
                # Thresholds loaded from config/insider_strategy_thresholds.yaml
                "min_signal_strength": 0.60,
                "min_confidence": 0.50,
                "max_position_pct": 0.05,
                "default_time_horizon_hours": 72,
                "max_fp_probability": 0.30,
                "min_liquidity_usd": 5000.0,
            },
            description="Trade on fresh wallet insider signals with configurable thresholds",
            tags=["insider", "fresh-wallet", "information", "agent04"],
        )
        registered_count += 1
        logger.info(
            "strategy_registered",
            strategy="insider_signal",
            agent="agent04",
        )
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy="insider_signal",
            error=str(e),
        )
    
    logger.info(
        "agent04_strategies_registered",
        count=registered_count,
        total_expected=6,
    )
    
    return registered_count


if __name__ == "__main__":
    """Register Agent 04 strategies when run directly."""
    from polytrader.core.logging import setup_logging
    
    setup_logging()
    
    registry = StrategyRegistry()
    count = register_agent04_strategies(registry)
    
    print(f"\n✓ Registered {count} Agent 04 strategies")
    print("\nStrategies:")
    print("  1. information_asymmetry - Detect information before priced in")
    print("  2. whale_following - Follow high-performing whales")
    print("  3. information_flow - Detect trader cascades")
    print("  4. predictive_orderflow - Predict from order flow")
    print("  5. enhanced_whale_following - Whale following with quality scoring")
    print("  6. insider_signal - Fresh wallet insider detection")