#!/usr/bin/env python3
"""
Register Agent 03 (Arbitrage Specialist) with strategies.

This script registers the arbitrage strategies and then registers Agent 03
with those strategies in the agent competition system.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import (
    register_arbitrage_strategies,
)

setup_logging()
logger = get_logger(__name__)


def main() -> None:
    """Main entry point."""
    print("=" * 70)
    print("Agent 03: Arbitrage Specialist - Registration")
    print("=" * 70)
    
    # Step 1: Initialize registries
    print("\n[1/3] Initializing registries...")
    strategy_registry = StrategyRegistry()
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    
    # Step 2: Register arbitrage strategies
    print("\n[2/3] Registering arbitrage strategies...")
    num_strategies = register_arbitrage_strategies(strategy_registry)
    print(f"  ✅ Registered {num_strategies} strategies")
    
    # List registered strategies
    print("\n  Registered strategies:")
    strategy_names = [
        "statistical_arbitrage",
        "correlation_arbitrage",
        "cross_platform_arbitrage",
    ]
    
    for strategy_name in strategy_names:
        info = strategy_registry.get(strategy_name)
        if info:
            print(f"    - {strategy_name} (v{info.version})")
        else:
            print(f"    ⚠️  {strategy_name} - NOT FOUND")
    
    # Step 3: Register Agent 03
    print("\n[3/3] Registering Agent 03 (Arbitrage Specialist)...")
    
    try:
        agent_registry.register_agent(
            agent_name="arbitrage_specialist",
            strategy_names=strategy_names,
            description="All forms of arbitrage across markets, time, and semantics",
            specialization="arbitrage",
            substrategies=[
                "Statistical Arbitrage",
                "Correlation Arbitrage",
                "Cross-Platform Arbitrage",
                "Temporal Arbitrage (future)",
                "Oracle Arbitrage (future)",
            ],
        )
        
        print("  ✅ Agent 03 registered successfully")
        
        # Verify registration
        metadata = agent_registry.get_agent_metadata("arbitrage_specialist")
        if metadata:
            print(f"\n  Agent Metadata:")
            print(f"    Name: {metadata.agent_name}")
            print(f"    Description: {metadata.description}")
            print(f"    Specialization: {metadata.specialization}")
            print(f"    Strategies: {len(metadata.strategy_names)}")
            for strategy in metadata.strategy_names:
                print(f"      - {strategy}")
        
        # Test strategy instantiation
        print(f"\n  Testing strategy instantiation...")
        strategies = agent_registry.get_agent_strategies("arbitrage_specialist")
        if strategies:
            print(f"  ✅ Successfully instantiated {len(strategies)} strategies")
            for strategy in strategies:
                print(f"    - {strategy.name} (v{strategy.version})")
        else:
            print(f"  ⚠️  No strategies instantiated")
        
    except ValueError as e:
        print(f"  ❌ Agent registration failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"  ❌ Unexpected error: {e}")
        logger.exception("agent_registration_error")
        sys.exit(1)
    
    # Summary
    print("\n" + "=" * 70)
    print("✅ REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nAgent 03 (Arbitrage Specialist) is ready for backtesting!")
    print("\nNext steps:")
    print("  1. Run individual strategy tests:")
    print("     python scripts/backtest_cli.py backtest run \\")
    print("       --strategy statistical_arbitrage \\")
    print("       --start 2024-01-01 --end 2024-12-31 \\")
    print("       --capital 10000")
    print("\n  2. Run agent competition:")
    print("     python scripts/agent_competition.py run \\")
    print("       --agents arbitrage_specialist \\")
    print("       --start 2024-01-01 --end 2024-12-31 \\")
    print("       --capital 10000")
    print()


if __name__ == "__main__":
    main()
