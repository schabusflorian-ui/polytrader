#!/usr/bin/env python3
"""
Register Agent 06 - Market Maker.

Agent 06 specializes in market making with orderbook intelligence.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.register_agent06_strategies import register_agent06_strategies
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def register_agent_06() -> None:
    """Register Agent 06 - Market Maker.

    Agent 06 implements market making strategies:
    1. OrderFlow Strategy - Exploit orderbook imbalances and informed flow
    2. Spread Capture Strategy - Pure market making through spread capture
    3. Liquidity Farming Strategy - Diversified liquidity provision
    4. Bonding Strategy - High-probability near-settlement plays

    These strategies focus on microstructure edge rather than fundamental analysis.
    """
    print("=" * 80)
    print("Agent 06: Market Maker Registration")
    print("=" * 80)
    print()

    # Step 1: Register strategies
    print("Step 1: Registering strategies...")
    strategy_registry = StrategyRegistry()
    count = register_agent06_strategies(strategy_registry)
    print(f"✅ Registered {count} strategies")
    print()

    # Verify strategies
    print("Registered strategies:")
    for strategy_name in [
        "orderflow_strategy",
        "spread_capture_strategy",
        "liquidity_farming_strategy",
        "bonding_strategy",
    ]:
        metadata = strategy_registry.get(strategy_name)
        if metadata:
            print(f"  ✅ {strategy_name}")
            print(f"      {metadata.description}")
        else:
            print(f"  ❌ {strategy_name} - NOT FOUND")
    print()

    # Step 2: Register agent
    print("Step 2: Registering Agent 06...")
    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)

    try:
        agent_registry.register_agent(
            agent_name="market_maker",
            strategy_names=[
                "orderflow_strategy",
                "spread_capture_strategy",
                "liquidity_farming_strategy",
                "bonding_strategy",
            ],
            description="Market maker with orderbook intelligence - exploits microstructure signals",
            specialization="market-making",
            substrategies=[
                "Order Flow Alpha",
                "Spread Capture",
                "Liquidity Farming",
                "Bonding Strategy",
            ],
        )
        print("✅ Agent 06 (market_maker) registered successfully")
        print()

    except Exception as e:
        print(f"❌ Agent registration failed: {e}")
        logger.error("agent_06_registration_failed", error=str(e), exc_info=True)
        sys.exit(1)

    # Step 3: Verify agent
    print("Step 3: Verifying agent registration...")
    agent_metadata = agent_registry.get_agent_metadata("market_maker")
    if agent_metadata:
        print(f"✅ Agent verified: {agent_metadata.agent_name}")
        print(f"   Specialization: {agent_metadata.specialization}")
        print(f"   Description: {agent_metadata.description}")
        print(f"   Strategies: {', '.join(agent_metadata.strategy_names)}")
        print(f"   Substrategies: {', '.join(agent_metadata.substrategies)}")
    else:
        print("❌ Agent not found after registration")
        sys.exit(1)
    print()

    # Step 4: Summary
    print("=" * 80)
    print("Registration Summary")
    print("=" * 80)
    print()
    print("Agent 06 (Market Maker) is now ready!")
    print()
    print("Strategy Focus:")
    print("  • OrderFlow: Exploit orderbook imbalances and informed trading")
    print("  • SpreadCapture: Pure market making through spread capture")
    print("  • LiquidityFarming: Diversified liquidity provision")
    print("  • Bonding: High-probability near-settlement plays")
    print()
    print("Risk Profile:")
    print("  • Stop-loss: -2% to -5% (inventory management)")
    print("  • Take-profit: +1% to +2% (spread capture)")
    print("  • Time exits: 4-24 hours (inventory turnover)")
    print()
    print("Next Steps:")
    print("  1. Start real-time orderbook collection:")
    print("     python scripts/start_agent06_collection.py")
    print()
    print("  2. Run agent backtest (when historical orderbook data available):")
    print("     python scripts/agent_competition.py run --agents market_maker")
    print()
    print("  3. Monitor live trading:")
    print("     python scripts/monitor_agent.py --agent market_maker")
    print()
    print("=" * 80)


def main():
    """Main entry point."""
    try:
        register_agent_06()
    except KeyboardInterrupt:
        print("\n\nRegistration cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Registration failed: {e}")
        logger.error("agent_06_registration_error", error=str(e), exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
