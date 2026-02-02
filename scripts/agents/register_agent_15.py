#!/usr/bin/env python3
"""
Register Agent 15 (Microstructure & Strategy Enhancement) strategies.

This script registers microstructure-based trading strategies:
1. Imbalance Reversion Strategy - Mean reversion on extreme orderbook imbalances
2. Informed Flow Following Strategy - Momentum following large informed orders
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_microstructure_strategies import register_microstructure_strategies

setup_logging()
logger = get_logger(__name__)

def main():
    """Register Agent 15 microstructure strategies."""
    print("\n" + "=" * 70)
    print("REGISTERING AGENT 15: MICROSTRUCTURE & STRATEGY ENHANCEMENT")
    print("=" * 70)
    
    # Get strategy registry
    registry = StrategyRegistry()
    
    # Register microstructure strategies
    print("\nRegistering microstructure strategies...")
    count = register_microstructure_strategies(registry)
    
    print(f"\n✅ Registered {count} microstructure strategies")
    
    # List all strategies
    print("\nAvailable strategies:")
    strategies = registry.list_all()
    for strategy_name in strategies:
        if "microstructure" in strategy_name or "imbalance" in strategy_name or "informed" in strategy_name:
            print(f"  - {strategy_name}")
    
    # Show details
    print("\nStrategy Details:")
    for strategy_name in ["microstructure_imbalance_reversion", "microstructure_informed_flow_following"]:
        if strategy_name in strategies:
            try:
                strategy = registry.create_instance(strategy_name)
                metadata = registry.get_metadata(strategy_name)
                print(f"\n  {strategy.name} (v{strategy.version})")
                print(f"    Class: {strategy.__class__.__name__}")
                print(f"    Stateful: {strategy.is_stateful}")
                if metadata:
                    print(f"    Description: {metadata.description}")
                    print(f"    Tags: {', '.join(metadata.tags)}")
            except Exception as e:
                print(f"  ❌ {strategy_name}: {e}")
    
    print("\n" + "=" * 70)
    print("✅ REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nAgent 15 strategies are now available for:")
    print("  • Signal generation via API")
    print("  • Backtesting via CLI")
    print("  • Live trading via orchestrator")
    print("\nThese strategies analyze:")
    print("  • Orderbook imbalances")
    print("  • Large order flow (whale activity)")
    print("  • Hidden orders (iceberg detection)")
    print("  • Order flow toxicity (VPIN)")
    print("  • Market impact models")
    print("\nExample usage:")
    print("  python scripts/backtest_cli.py run --strategy microstructure_imbalance_reversion \\")
    print("    --start 2026-01-17 --end 2026-01-18 --capital 10000")
    print()
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
