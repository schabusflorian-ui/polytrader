#!/usr/bin/env python3
"""
Verify all 11 agents are deployed in Railway database.
Run via: railway run -s data-collection python scripts/railway/verify_agents.py
"""
import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from polytrader.agents.state_manager import AgentStateManager
from polytrader.core.storage.postgres_store import PostgresStore


def main():
    print("=" * 70)
    print("  VERIFYING AGENT DEPLOYMENT IN RAILWAY DATABASE")
    print("=" * 70)
    print()

    # Get database URL
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        return 1

    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)

    print(f"Database: {database_url.split('@')[1] if '@' in database_url else 'unknown'}")
    print()

    try:
        # Initialize storage and state manager
        store = PostgresStore(database_url)
        state_manager = AgentStateManager(store)

        # List all agents
        agents = state_manager.list_agents()

        if not agents:
            print("❌ NO AGENTS FOUND IN DATABASE")
            return 1

        print(f"✅ Found {len(agents)} agents in database:")
        print()

        # Display agent details
        total_capital = 0
        total_strategies = 0

        for agent in sorted(agents, key=lambda a: a.agent_name):
            strategy_count = len(agent.active_strategy_names)
            total_capital += agent.allocated_capital
            total_strategies += strategy_count

            print(f"  {agent.agent_name}:")
            print(f"    Lifecycle: {agent.lifecycle_stage.value}")
            print(f"    Mode: {agent.deployment_mode}")
            print(f"    Strategies: {strategy_count} - {', '.join(agent.active_strategy_names)}")
            print(f"    Capital: ${agent.allocated_capital:,.0f}")
            print(f"    Regime: {agent.current_regime}")
            print()

        print("=" * 70)
        print(f"SUMMARY:")
        print(f"  Total Agents: {len(agents)}")
        print(f"  Total Strategies: {total_strategies}")
        print(f"  Total Capital: ${total_capital:,.0f}")
        print("=" * 70)
        print()

        # Check expected agents
        expected_agents = [
            'agent_01', 'agent_02', 'agent_03', 'agent_04', 'agent_05',
            'agent_06', 'agent_07', 'agent_08', 'agent_09', 'agent_10',
            'agent_15'
        ]

        deployed_names = [a.agent_name for a in agents]
        missing = [name for name in expected_agents if name not in deployed_names]

        if missing:
            print(f"⚠️  WARNING: Missing agents: {', '.join(missing)}")
            return 1
        else:
            print("✅ All 11 expected agents deployed successfully!")
            return 0

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
