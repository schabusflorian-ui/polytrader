#!/usr/bin/env python3
"""
Register Agent 01 (Value Hunter) with the AgentStrategyRegistry.

This script:
1. Gets the StrategyRegistry
2. Gets the AgentStrategyRegistry
3. Registers Agent 01 with its strategies
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

setup_logging()
logger = get_logger(__name__)

def main():
    """Register Agent 01."""
    print("\n" + "=" * 70)
    print("REGISTERING AGENT 01 (VALUE HUNTER)")
    print("=" * 70)
    
    # Get registries
    strategy_registry = StrategyRegistry()
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    
    # Verify strategies exist
    print("\nVerifying strategies...")
    required_strategies = ["value_based_market_selection", "clear_win_detection"]
    available_strategies = strategy_registry.list_strategies()
    
    for strategy_name in required_strategies:
        if strategy_name in available_strategies:
            print(f"  ✅ {strategy_name}")
        else:
            print(f"  ❌ {strategy_name} - NOT FOUND!")
            print("\n⚠️  Please run: python3 scripts/register_value_hunter.py first")
            sys.exit(1)
    
    # Register Agent 01
    print("\nRegistering agent...")
    agent_registry.register_agent(
        agent_name="value_hunter",
        strategy_names=required_strategies,
        description="Value-based trading strategies focusing on fundamental mispricing",
        specialization="value-based",
        substrategies=[
            "Value-Based Market Selection",
            "Clear Win Detection",
            "Value Research",
            "Sharp Betting",
            "Small Bankroll Optimization",
        ],
    )
    
    print("✅ Agent registered successfully!")
    
    # Verify registration
    print("\nVerifying registration...")
    agent = agent_registry.get_agent("value_hunter")
    
    print(f"\n  Agent Name: {agent.name}")
    print(f"  Description: {agent.description}")
    print(f"  Specialization: {agent.specialization}")
    print(f"  Strategies: {', '.join(agent.strategy_names)}")
    print(f"  Substrategies:")
    for substrategy in agent.substrategies:
        print(f"    - {substrategy}")
    
    # List all agents
    print("\nAll registered agents:")
    all_agents = agent_registry.list_agents()
    for agent_name in all_agents:
        agent_info = agent_registry.get_agent(agent_name)
        print(f"  - {agent_name} ({len(agent_info.strategy_names)} strategies)")
    
    print("\n" + "=" * 70)
    print("✅ AGENT REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nNext steps:")
    print("  1. Test: python3 scripts/test_agent.py --agent value_hunter")
    print("  2. Backtest: python3 scripts/run_agent_backtest.py --agent value_hunter")
    print()

if __name__ == "__main__":
    main()
