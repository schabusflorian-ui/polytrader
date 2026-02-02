#!/usr/bin/env python3
"""
Register all enhanced Agent 01 strategies.

Registers the 5 value-based strategies:
1. ValueBasedMarketSelection (original, enhanced)
2. ClearWinDetection (original)
3. MomentumValueStrategy (new)
4. MeanReversionValueStrategy (new)
5. TimeDecayValueStrategy (new)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy

setup_logging()
logger = get_logger(__name__)


def register_all_agent01_strategies():
    """Register all Agent 01 strategies."""
    registry = StrategyRegistry()
    
    strategies = [
        ("value_based_market_selection", ValueBasedMarketSelection, {
            "margin_of_safety": 0.2,
            "min_edge_threshold": 0.05,
            "min_confidence": 0.7,
            "use_category_priors": True,  # Enhanced!
        }),
        ("clear_win_detection", ClearWinDetection, {
            "max_margin": 0.15,
            "min_probability": 0.75,
        }),
        ("momentum_value_strategy", MomentumValueStrategy, {
            "min_momentum_strength": 0.02,
            "min_momentum_consistency": 0.7,
            "min_volume_confirmation": 1.5,
            "min_edge_threshold": 0.05,
        }),
        ("mean_reversion_value_strategy", MeanReversionValueStrategy, {
            "min_deviation_zscore": 2.0,
            "max_volume_spike": 2.5,
            "mean_reversion_pct": 0.8,
            "min_edge_threshold": 0.05,
        }),
        ("time_decay_value_strategy", TimeDecayValueStrategy, {
            "max_time_to_close_hours": 24.0,
            "min_time_to_close_hours": 1.0,
            "min_stability_score": 0.7,
            "min_edge_threshold": 0.05,
        }),
    ]
    
    print("\n" + "=" * 70)
    print("AGENT 01 - ENHANCED STRATEGY REGISTRATION")
    print("=" * 70)
    
    for name, strategy_class, params in strategies:
        try:
            # Register the class with default config
            registry.register(
                strategy_class=strategy_class,
                default_config=params,
                name=name,
            )
            
            # Create instance to show version
            instance = strategy_class(**params)
            
            print(f"\n✅ Registered: {name}")
            print(f"   Class: {strategy_class.__name__}")
            print(f"   Version: {instance.version}")
            print(f"   Parameters: {params}")
            
            logger.info(
                "strategy_registered",
                name=name,
                class_name=strategy_class.__name__,
                version=instance.version,
            )
            
        except Exception as e:
            print(f"\n❌ Failed to register: {name}")
            print(f"   Error: {str(e)}")
            logger.error(
                "strategy_registration_failed",
                name=name,
                error=str(e),
                exc_info=True,
            )
    
    # List all registered
    all_strategies = registry.list_all()
    
    print("\n" + "=" * 70)
    print(f"TOTAL REGISTERED: {len(all_strategies)} strategies")
    print("=" * 70)
    
    for strat_name in all_strategies:
        print(f"  - {strat_name}")
    
    print("\n" + "=" * 70)
    print("Registration complete!")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    register_all_agent01_strategies()
