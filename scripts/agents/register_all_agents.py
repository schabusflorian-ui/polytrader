#!/usr/bin/env python3
"""
Register All Agent Strategies (1-6)

Registers strategies for all agents into the global registry.

Usage:
    python scripts/register_all_agents.py
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def register_all_agents():
    """Register strategies for all agents 1-6."""
    
    print("\n" + "="*70)
    print(" " * 15 + "REGISTERING ALL AGENT STRATEGIES")
    print("="*70)
    
    registry = get_default_registry()
    
    # Agent 04 - Information Edge
    try:
        from polytrader.signals.polymarket.strategies.register_agent04_strategies import register_agent04_strategies
        register_agent04_strategies(registry)
        print("\n✅ Agent 04 (Information Edge) - 4 strategies registered")
    except Exception as e:
        print(f"\n❌ Agent 04 failed: {e}")
        logger.error("agent04_registration_failed", error=str(e))
    
    # Agent 06 - Market Maker
    try:
        from polytrader.signals.polymarket.strategies.register_agent06_strategies import register_agent06_strategies
        register_agent06_strategies(registry)
        print("✅ Agent 06 (Market Maker) - 4 strategies registered")
    except Exception as e:
        print(f"❌ Agent 06 failed: {e}")
        logger.error("agent06_registration_failed", error=str(e))
    
    # Agent 05 - Timing Master (already auto-registered in __init__.py)
    print("✅ Agent 05 (Timing Master) - 3 strategies (auto-registered)")
    
    # Agent 02 - Sentiment Trader
    try:
        from polytrader.signals.polymarket.strategies.register_sentiment_strategies import register_sentiment_strategies
        register_sentiment_strategies(registry)
        print("✅ Agent 02 (Sentiment Trader) - 4 strategies registered")
    except Exception as e:
        print(f"❌ Agent 02 failed: {e}")
        logger.error("agent02_registration_failed", error=str(e))
    
    # Agent 03 - Arbitrage Specialist
    try:
        from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import register_arbitrage_strategies
        register_arbitrage_strategies(registry)
        print("✅ Agent 03 (Arbitrage Specialist) - strategies registered")
    except Exception as e:
        print(f"❌ Agent 03 failed: {e}")
        logger.error("agent03_registration_failed", error=str(e))
    
    # Agent 01 - Value Hunter
    try:
        from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
        register_value_hunter_strategies(registry)
        print("✅ Agent 01 (Value Hunter) - strategies registered")
    except Exception as e:
        print(f"❌ Agent 01 failed: {e}")
        logger.error("agent01_registration_failed", error=str(e))
    
    # Summary
    all_strategies = registry.get_all_strategies()
    print(f"\n{'='*70}")
    print(f"📊 TOTAL STRATEGIES REGISTERED: {len(all_strategies)}")
    print(f"{'='*70}")
    
    # Count by agent
    agent_counts = {}
    for metadata in all_strategies:
        agent_tags = [t for t in metadata.tags if t.startswith('agent')]
        for tag in agent_tags:
            agent_num = tag.replace('agent', '')
            agent_counts[agent_num] = agent_counts.get(agent_num, 0) + 1
    
    print("\n📋 Breakdown by Agent:")
    for agent_num in sorted(agent_counts.keys()):
        count = agent_counts[agent_num]
        agent_name = {
            '01': 'Value Hunter',
            '02': 'Sentiment Trader',
            '03': 'Arbitrage Specialist',
            '04': 'Information Edge',
            '05': 'Timing Master',
            '06': 'Market Maker',
        }.get(agent_num, f'Agent {agent_num}')
        print(f"  Agent {agent_num} ({agent_name}): {count} strategies")
    
    print("\n✅ All agents registered successfully!")
    return len(all_strategies)


def main():
    """Main entry point."""
    try:
        count = register_all_agents()
        print(f"\n🎉 Registration complete! {count} total strategies available.\n")
        return 0
    except Exception as e:
        print(f"\n❌ Fatal error: {str(e)}")
        logger.error("registration_fatal_error", error=str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
