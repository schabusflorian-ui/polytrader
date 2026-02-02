#!/usr/bin/env python3
"""
Register Value Hunter strategies with the StrategyRegistry.

This script registers both Value Hunter strategies:
1. Value-Based Market Selection
2. Clear Win Detection
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies

setup_logging()
logger = get_logger(__name__)

def main():
    """Register Value Hunter strategies."""
    print("\n" + "=" * 70)
    print("REGISTERING VALUE HUNTER STRATEGIES")
    print("=" * 70)
    
    # Get strategy registry
    registry = StrategyRegistry()
    
    # Register Value Hunter strategies
    print("\nRegistering strategies...")
    count = register_value_hunter_strategies(registry)
    
    print(f"\n✅ Registered {count} Value Hunter strategies")
    
    # List all strategies
    print("\nAvailable strategies:")
    strategies = registry.list_all()
    for strategy_name in strategies:
        print(f"  - {strategy_name}")
    
    # Show details
    print("\nStrategy Details:")
    for strategy_name in ["value_based_market_selection", "clear_win_detection"]:
        if strategy_name in strategies:
            strategy = registry.create_instance(strategy_name)
            print(f"\n  {strategy.name} (v{strategy.version})")
            print(f"    Type: {strategy.__class__.__name__}")
            print(f"    Stateful: {strategy.is_stateful}")
    
    print("\n" + "=" * 70)
    print("✅ REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nNext steps:")
    print("  1. Run: python3 scripts/register_agent_01.py")
    print("  2. Test: python3 scripts/test_agent.py --agent value_hunter")
    print()

if __name__ == "__main__":
    main()
