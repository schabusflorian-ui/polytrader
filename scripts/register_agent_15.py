#!/usr/bin/env python3
"""
Register Agent 15 (Microstructure & Strategy Enhancement) with the AgentStrategyRegistry.

This script:
1. Gets the StrategyRegistry
2. Registers microstructure strategies
3. Gets the AgentStrategyRegistry
4. Registers Agent 15 with its strategies
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_microstructure_strategies import (
    register_microstructure_strategies,
)

setup_logging()
logger = get_logger(__name__)

def main():
    """Register Agent 15."""
    print("\n" + "=" * 70)
    print("REGISTERING AGENT 15 (MICROSTRUCTURE & STRATEGY ENHANCEMENT)")
    print("=" * 70)
    
    # Get strategy registry
    strategy_registry = StrategyRegistry()
    
    # Register microstructure strategies
    print("\nRegistering microstructure strategies...")
    count = register_microstructure_strategies(strategy_registry)
    print(f"✅ Registered {count} microstructure strategies")
    
    # Verify strategies exist
    print("\nVerifying strategies...")
    required_strategies = [
        "microstructure_imbalance_reversion",
        "microstructure_informed_flow_following"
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
        print("\n⚠️  Some strategies were not registered properly!")
        print("Available strategies:", available_strategies)
        sys.exit(1)
    
    # Get agent registry
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    
    # Register Agent 15
    print("\nRegistering agent...")
    agent_registry.register_agent(
        agent_name="microstructure_enhancement",
        strategy_names=required_strategies,
        description="Advanced microstructure analysis and orderbook-based trading strategies",
        specialization="microstructure",
        substrategies=[
            "Imbalance Reversion (Mean Reversion)",
            "Informed Flow Following (Momentum)",
            "Liquidity Event Detection",
            "Hidden Order Detection",
            "Order Flow Toxicity (VPIN)",
            "Market Impact Estimation",
            "Strategy Comparison Framework",
            "Regime Detection",
        ],
    )
    
    print("✅ Agent registered successfully!")
    
    # Verify registration
    print("\nVerifying registration...")
    agent = agent_registry.get_agent("microstructure_enhancement")
    
    print(f"\n  Agent Name: {agent.name}")
    print(f"  Description: {agent.description}")
    print(f"  Specialization: {agent.specialization}")
    print(f"  Strategies: {', '.join(agent.strategy_names)}")
    print(f"  Substrategies:")
    for substrategy in agent.substrategies:
        print(f"    - {substrategy}")
    
    # Show strategy details
    print("\n" + "=" * 70)
    print("STRATEGY DETAILS")
    print("=" * 70)
    
    for strategy_name in required_strategies:
        metadata = strategy_registry.get_metadata(strategy_name)
        if metadata:
            print(f"\n📊 {metadata.name} (v{metadata.version})")
            print(f"   Description: {metadata.description}")
            print(f"   Tags: {', '.join(metadata.tags)}")
            print(f"   Default Config:")
            for key, value in metadata.default_config.items():
                print(f"     - {key}: {value}")
            if metadata.min_liquidity:
                print(f"   Min Liquidity: ${metadata.min_liquidity}")
            if metadata.min_time_to_close_hours:
                print(f"   Min Time to Close: {metadata.min_time_to_close_hours}h")
            if metadata.max_time_to_close_hours:
                print(f"   Max Time to Close: {metadata.max_time_to_close_hours}h")
    
    # List all agents
    print("\n" + "=" * 70)
    print("ALL REGISTERED AGENTS")
    print("=" * 70)
    all_agents = agent_registry.list_agents()
    for agent_name in all_agents:
        agent_info = agent_registry.get_agent(agent_name)
        print(f"  - {agent_name} ({len(agent_info.strategy_names)} strategies)")
    
    print("\n" + "=" * 70)
    print("✅ AGENT REGISTRATION COMPLETE")
    print("=" * 70)
    print("\nNext steps:")
    print("  1. Test strategies:")
    print("     python3 -m pytest tests/test_microstructure_strategies.py -v")
    print("  2. Run integration test:")
    print("     python3 scripts/test_microstructure_integration.py")
    print("  3. Test agent:")
    print("     python3 scripts/test_agent.py --agent microstructure_enhancement")
    print("  4. Backtest:")
    print("     python3 scripts/run_agent_backtest.py --agent microstructure_enhancement")
    print()

if __name__ == "__main__":
    main()
