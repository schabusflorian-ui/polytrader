#!/usr/bin/env python3
"""
Simple registration for Agent 03 strategies (avoids circular imports).

This script directly registers strategies without using the full agent system.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Import only what we need to avoid circular imports
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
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


def main():
    """Register arbitrage strategies."""
    print("=" * 70)
    print("Agent 03: Arbitrage Specialist - Simple Registration")
    print("=" * 70)
    
    print("\nRegistering strategies...")
    
    registry = StrategyRegistry()
    
    # Register Statistical Arbitrage
    try:
        registry.register(
            StatisticalArbitrageStrategy,
            default_config={
                "min_deviation": 0.02,
                "min_liquidity": 10000.0,
                "max_time_to_close_hours": 168.0,
                "min_outcomes": 2,
            },
        )
        print("  ✅ statistical_arbitrage")
    except Exception as e:
        print(f"  ❌ statistical_arbitrage: {e}")
    
    # Register Correlation Arbitrage
    try:
        registry.register(
            CorrelationArbitrageStrategy,
            default_config={
                "mispricing_threshold": 0.05,
                "min_correlation": 0.3,
                "min_liquidity": 10000.0,
                "max_time_to_close_hours": 168.0,
            },
        )
        print("  ✅ correlation_arbitrage")
    except Exception as e:
        print(f"  ❌ correlation_arbitrage: {e}")
    
    # Register Cross-Platform Arbitrage
    try:
        registry.register(
            CrossPlatformArbitrageStrategy,
            default_config={
                "min_net_profit": 0.03,
                "min_liquidity": 10000.0,
                "max_position_size": 50000.0,
                "max_time_to_close_hours": 168.0,
            },
        )
        print("  ✅ cross_platform_arbitrage")
    except Exception as e:
        print(f"  ❌ cross_platform_arbitrage: {e}")
    
    # Register Triangular Arbitrage
    try:
        registry.register(
            TriangularArbitrageStrategy,
            default_config={
                "min_edge": 0.03,
                "min_liquidity": 5000.0,
                "max_markets_per_cluster": 5,
                "min_confidence_for_logical": 0.8,
            },
        )
        print("  ✅ triangular_arbitrage")
    except Exception as e:
        print(f"  ❌ triangular_arbitrage: {e}")
    
    print("\n" + "=" * 70)
    print("✅ REGISTRATION COMPLETE")
    print("=" * 70)
    
    print("\nRegistered strategies:")
    for name in registry.list_all():
        info = registry.get(name)
        if info and any(x in name for x in ['statistical', 'correlation', 'cross_platform', 'triangular']):
            print(f"  - {name} (v{info.version})")
    
    print("\nNext steps:")
    print("  Test a strategy:")
    print("    python3 -m polytrader.backtest.cli backtest run \\")
    print("      --strategy statistical_arbitrage \\")
    print("      --start 2024-01-01 --end 2024-12-31 \\")
    print("      --capital 10000")
    print()


if __name__ == "__main__":
    main()
