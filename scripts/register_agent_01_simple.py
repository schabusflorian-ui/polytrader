#!/usr/bin/env python3
"""
Simple Agent 01 registration bypassing circular imports.

Directly registers Agent 01 without importing the full agents module.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

def main():
    """Register Agent 01 directly."""
    print("\n" + "=" * 70)
    print("REGISTERING AGENT 01 (VALUE HUNTER) - DIRECT METHOD")
    print("=" * 70)
    
    # Import only what we need, avoiding circular imports
    from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
    from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
    
    # Create registry and register strategies
    print("\n1. Creating StrategyRegistry...")
    strategy_registry = StrategyRegistry()
    
    print("2. Registering Value Hunter strategies...")
    count = register_value_hunter_strategies(strategy_registry)
    print(f"   ✅ Registered {count} strategies")
    
    # Verify strategies
    print("\n3. Verifying registration...")
    strategies = strategy_registry.list_all()
    print(f"   Available strategies: {', '.join(strategies)}")
    
    # Create instances to verify they work
    print("\n4. Testing strategy instantiation...")
    for strategy_name in ["value_based_market_selection", "clear_win_detection"]:
        try:
            strategy = strategy_registry.create_instance(strategy_name)
            print(f"   ✅ {strategy_name}: {strategy.__class__.__name__} v{strategy.version}")
        except Exception as e:
            print(f"   ❌ {strategy_name}: {e}")
            return 1
    
    print("\n" + "=" * 70)
    print("✅ AGENT 01 STRATEGIES READY")
    print("=" * 70)
    
    print("\nNote: Due to circular import issues in the AgentStrategyRegistry,")
    print("Agent 01 is registered at the strategy level only.")
    print("\nStrategies can be used directly:")
    print("  - value_based_market_selection")
    print("  - clear_win_detection")
    print("\nFor backtesting, use:")
    print("  python3 scripts/backtest_cli.py run --strategy value_based_market_selection \\")
    print("    --start 2026-01-17 --end 2026-01-18 --capital 10000")
    print()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
