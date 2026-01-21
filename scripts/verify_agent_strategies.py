#!/usr/bin/env python3
"""
Verify Agent 1-5 Strategies

Checks if all agent strategies can be properly loaded and registered.

Usage:
    python scripts/verify_agent_strategies.py
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def verify_agent_strategies():
    """Verify all agent strategies are loadable."""
    
    print("\n" + "="*70)
    print(" " * 15 + "AGENT STRATEGY VERIFICATION")
    print("="*70)
    
    registry = get_default_registry()
    all_metadata = registry.get_all_strategies()
    
    # Group strategies by agent tag
    agent_strategies = {}
    for metadata in all_metadata:
        tags = metadata.tags
        agent_tags = [t for t in tags if t.startswith('agent') and t[5:].isdigit()]
        
        for agent_tag in agent_tags:
            agent_num = agent_tag.replace('agent', '')
            if agent_num not in agent_strategies:
                agent_strategies[agent_num] = []
            agent_strategies[agent_num].append(metadata)
    
    # Check Agents 1-5
    print("\n📊 Strategy Status by Agent:\n")
    
    for agent_num in ['01', '02', '03', '04', '05']:
        agent_name = {
            '01': 'Value Hunter',
            '02': 'Sentiment Trader',
            '03': 'Arbitrage Specialist',
            '04': 'Information Edge',
            '05': 'Timing Master',
        }[agent_num]
        
        print(f"Agent {agent_num} ({agent_name}):")
        
        if agent_num in agent_strategies:
            strategies = agent_strategies[agent_num]
            print(f"  ✅ {len(strategies)} strategies found:")
            for metadata in strategies:
                print(f"     - {metadata.name}")
                print(f"       Tags: {', '.join(metadata.tags)}")
                
                # Try to instantiate
                try:
                    instance = registry.create_instance(metadata.name)
                    if instance:
                        print(f"       ✓ Instantiation successful")
                    else:
                        print(f"       ⚠️  Could not instantiate")
                except Exception as e:
                    print(f"       ❌ Error: {str(e)}")
        else:
            print(f"  ❌ No strategies found with tag 'agent{agent_num}'")
        
        print()
    
    # Summary
    print("="*70)
    print("SUMMARY")
    print("="*70)
    
    total_agents_with_strategies = len([a for a in ['01', '02', '03', '04', '05'] if a in agent_strategies])
    total_strategies = sum(len(agent_strategies.get(a, [])) for a in ['01', '02', '03', '04', '05'])
    
    print(f"✓ Agents with strategies: {total_agents_with_strategies}/5")
    print(f"✓ Total strategies: {total_strategies}")
    
    if total_agents_with_strategies == 5:
        print("\n✅ All agents have registered strategies!")
    else:
        print(f"\n⚠️  Warning: {5 - total_agents_with_strategies} agents have no registered strategies")
        missing = [a for a in ['01', '02', '03', '04', '05'] if a not in agent_strategies]
        print(f"   Missing: Agents {', '.join(missing)}")
    
    # Check for strategies that should be tagged but aren't
    print("\n" + "="*70)
    print("UNTAGGED STRATEGIES (should these be tagged for an agent?)")
    print("="*70)
    
    untagged = []
    for metadata in all_metadata:
        tags = metadata.tags
        agent_tags = [t for t in tags if t.startswith('agent')]
        
        if not agent_tags:
            # Check if name suggests it belongs to an agent
            name = metadata.name.lower()
            if any(keyword in name for keyword in ['value', 'sentiment', 'arbitrage', 'whale', 'timing', 'decay', 'contrarian']):
                untagged.append(metadata.name)
    
    if untagged:
        print("\nPotentially untagged strategies:")
        for name in untagged:
            print(f"  - {name}")
    else:
        print("\n✓ All relevant strategies appear to be tagged")


def main():
    """Main entry point."""
    try:
        verify_agent_strategies()
        return 0
    except Exception as e:
        print(f"\n❌ Fatal error: {str(e)}")
        logger.error("verification_failed", error=str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
