#!/usr/bin/env python3
"""
Register Agent 02 (Sentiment Trader) with the AgentStrategyRegistry.

This script:
1. Registers all sentiment strategies in StrategyRegistry
2. Registers Agent 02 with its strategies in AgentStrategyRegistry
3. Verifies registration and displays summary
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_sentiment_strategies import (
    register_sentiment_strategies,
)

setup_logging()
logger = get_logger(__name__)


def main():
    """Register Agent 02 (Sentiment Trader)."""
    print("\n" + "=" * 70)
    print("REGISTERING AGENT 02 (SENTIMENT TRADER)")
    print("=" * 70)
    
    # Get registries
    strategy_registry = StrategyRegistry()
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    
    # Register sentiment strategies
    print("\nRegistering sentiment strategies...")
    registered_count = register_sentiment_strategies(strategy_registry)
    print(f"✅ Registered {registered_count} strategies")
    
    # Verify strategies exist
    print("\nVerifying strategies...")
    required_strategies = [
        "sentiment_divergence",
        "contrarian_reversal",
        "sentiment_mean_reversion",
        "volatility_sentiment",
    ]
    available_strategies = strategy_registry.list_strategies()
    
    all_found = True
    for strategy_name in required_strategies:
        if strategy_name in available_strategies:
            print(f"  ✅ {strategy_name}")
        else:
            print(f"  ❌ {strategy_name} - NOT FOUND!")
            all_found = False
    
    if not all_found:
        print("\n⚠️  Some strategies are missing. Registration cannot continue.")
        sys.exit(1)
    
    # Register Agent 02
    print("\nRegistering agent...")
    try:
        agent_registry.register_agent(
            agent_name="sentiment_trader",
            strategy_names=required_strategies,
            description="Sentiment-based trading and mean reversion strategies",
            specialization="sentiment-based",
            substrategies=[
                "Sentiment-Based Trading",
                "Contrarian Reversal",
                "Mean Reversion/Reversal",
                "Volatility Mispricing",
            ],
        )
        print("✅ Agent registered successfully!")
    except Exception as e:
        print(f"❌ Agent registration failed: {e}")
        sys.exit(1)
    
    # Verify registration
    print("\nVerifying registration...")
    agent = agent_registry.get_agent("sentiment_trader")
    
    print(f"\n  Agent Name: {agent.agent_name}")
    print(f"  Description: {agent.description}")
    print(f"  Specialization: {agent.specialization}")
    print(f"  Version: {agent.version}")
    print(f"\n  Strategies ({len(agent.strategy_names)}):")
    for strategy_name in agent.strategy_names:
        strategy_meta = strategy_registry.get(strategy_name)
        if strategy_meta:
            print(f"    ✅ {strategy_name}")
            print(f"       Description: {strategy_meta.description}")
        else:
            print(f"    ❌ {strategy_name} - metadata not found")
    
    print(f"\n  Substrategies:")
    for substrategy in agent.substrategies:
        print(f"    - {substrategy}")
    
    # Display strategy details
    print("\n" + "-" * 70)
    print("STRATEGY DETAILS")
    print("-" * 70)
    
    for strategy_name in required_strategies:
        strategy_meta = strategy_registry.get(strategy_name)
        if strategy_meta:
            print(f"\n{strategy_name}:")
            print(f"  Description: {strategy_meta.description}")
            print(f"  Tags: {', '.join(strategy_meta.tags)}")
            if strategy_meta.min_liquidity:
                print(f"  Min Liquidity: ${strategy_meta.min_liquidity:,.0f}")
            if strategy_meta.min_volume_24h:
                print(f"  Min Volume 24h: ${strategy_meta.min_volume_24h:,.0f}")
    
    # List all agents
    print("\n" + "-" * 70)
    print("ALL REGISTERED AGENTS")
    print("-" * 70)
    all_agents = agent_registry.list_agents()
    for agent_name in all_agents:
        agent_info = agent_registry.get_agent(agent_name)
        print(f"  - {agent_name}: {len(agent_info.strategy_names)} strategies ({agent_info.specialization})")
    
    print("\n" + "=" * 70)
    print("✅ AGENT 02 REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nNext steps:")
    print("  1. Test individual strategies:")
    print("     python scripts/test_strategy.py sentiment_divergence")
    print("  2. Run agent backtest:")
    print("     python scripts/agent_competition.py run --agents sentiment_trader")
    print("  3. Compare with other agents:")
    print("     python scripts/agent_competition.py compare --agents value_hunter,sentiment_trader")
    print()


if __name__ == "__main__":
    main()
