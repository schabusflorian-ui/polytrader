#!/usr/bin/env python3
"""
Deploy Pilot Agent for Week 5 Self-Learning Validation

This script deploys agent_06 (Market Maker) as a pilot to validate the Week 5
self-learning system during paper trading.

Usage:
    python3 scripts/deployment/deploy_week5_pilot_agent.py
    python3 scripts/deployment/deploy_week5_pilot_agent.py --dry-run
"""

import sys
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.state_manager import AgentStateManager

setup_logging()
logger = get_logger(__name__)


def deploy_pilot_agent(dry_run: bool = False):
    """Deploy agent_06 as pilot for Week 5 validation.

    Args:
        dry_run: If True, print what would be done without actually deploying
    """
    print("\n" + "="*80)
    print(" " * 25 + "WEEK 5 PILOT DEPLOYMENT")
    print(" " * 20 + "Agent 06: Market Maker")
    print("="*80)

    if dry_run:
        print("\n🔍 DRY RUN MODE - No changes will be made\n")

    # Initialize state manager
    state_manager = AgentStateManager()

    # Agent configuration
    agent_name = "agent_06"
    agent_config = {
        "agent_name": agent_name,
        "lifecycle_stage": "PAPER",  # Start in paper trading
        "deployment_mode": "paper",  # Valid: training, paper, canary, live, retired
        "active_strategy_names": [
            "orderflow_strategy",
            "spread_capture_strategy",
            "liquidity_farming_strategy",
        ],
        "current_regime": "QUIET",  # Default regime
        "regime_strategy_map": {
            "HIGH_VOLATILITY": ["orderflow_strategy"],
            "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy"],
            "TRENDING": ["orderflow_strategy"],
            "MEAN_REVERTING": ["spread_capture_strategy"],
        },
        "allocated_capital": Decimal("10000"),  # $10K pilot capital
        "max_position_per_market": Decimal("500"),  # $500 max per market
        "max_total_exposure": Decimal("5000"),  # $5K max total
        "last_optimization_date": datetime.now(timezone.utc).isoformat(),
        "backtest_sharpe_ratio": 1.2,  # Baseline from tournament
        "deployment_date": datetime.now(timezone.utc).isoformat(),
        "notes": "Week 5 pilot deployment for self-learning validation",
    }

    print("\n📋 Deployment Configuration:")
    print(f"   Agent Name: {agent_name}")
    print(f"   Lifecycle Stage: {agent_config['lifecycle_stage']}")
    print(f"   Deployment Mode: {agent_config['deployment_mode']}")
    print(f"   Capital Allocated: ${agent_config['allocated_capital']:,.2f}")
    print(f"   Strategies: {len(agent_config['active_strategy_names'])}")
    for strategy in agent_config['active_strategy_names']:
        print(f"     - {strategy}")

    print(f"\n📊 Risk Limits:")
    print(f"   Max per market: ${agent_config['max_position_per_market']:,.2f}")
    print(f"   Max total exposure: ${agent_config['max_total_exposure']:,.2f}")

    print(f"\n🎯 Regime Configuration:")
    for regime, strategies in agent_config['regime_strategy_map'].items():
        print(f"   {regime}: {', '.join(strategies)}")

    if dry_run:
        print("\n✅ DRY RUN COMPLETE - Agent would be deployed with above configuration")
        return

    print("\n🚀 Deploying agent to database...")

    try:
        # Check if agent already exists
        existing = state_manager.load_deployment_state(agent_name)

        if existing:
            print(f"\n⚠️  Agent {agent_name} already exists in deployment_state")
            print("   Updating existing deployment...")

            # Update existing agent
            state_manager.update_deployment_state(
                agent_name=agent_name,
                updates={
                    "lifecycle_stage": agent_config["lifecycle_stage"],
                    "active_strategy_names": agent_config["active_strategy_names"],
                    "current_regime": agent_config["current_regime"],
                    "regime_strategy_map": agent_config["regime_strategy_map"],
                    "allocated_capital": agent_config["allocated_capital"],
                },
            )
            print("   ✅ Agent updated successfully")
        else:
            # Create new agent deployment
            from polytrader.agents.state_manager import LifecycleStage, AgentState

            agent_state = AgentState(
                agent_name=agent_name,
                agent_version="1.0.0",
                lifecycle_stage=LifecycleStage.PAPER,
                deployment_mode=agent_config["deployment_mode"],
                active_strategy_names=agent_config["active_strategy_names"],
                current_regime=agent_config["current_regime"],
                regime_strategy_map=agent_config["regime_strategy_map"],
                allocated_capital=agent_config["allocated_capital"],
                initial_capital=agent_config["allocated_capital"],
                created_at=datetime.now(timezone.utc),
            )

            state_manager.save_agent_state(agent_state)
            print(f"   ✅ Agent {agent_name} deployed successfully")

        print("\n📊 Verifying deployment...")

        # Verify deployment
        deployed_state = state_manager.load_deployment_state(agent_name)
        if deployed_state:
            print("   ✅ Deployment verified in database")
            print(f"   Agent name: {deployed_state.get('agent_name')}")
            print(f"   Stage: {deployed_state.get('lifecycle_stage')}")
            print(f"   Strategies: {len(deployed_state.get('active_strategy_names', []))}")
        else:
            print("   ❌ Verification failed - agent not found")
            return False

        print("\n" + "="*80)
        print(" " * 25 + "DEPLOYMENT COMPLETE")
        print("="*80)

        print("\n✅ Agent deployed and ready for paper trading")

        print("\n📝 Next Steps:")
        print("   1. Configure hourly learning checks:")
        print("      crontab -e")
        print("      # Add: 0 * * * * cd ~/polytrader && python3 scripts/learning/run_learning_checks.py")
        print("")
        print("   2. Start paper trading with deployed agent:")
        print("      python3 scripts/deployment/week5_paper_trading.py")
        print("")
        print("   3. Monitor learning system:")
        print("      python3 scripts/monitoring/paper_trading_monitor.py --live")
        print("")
        print("   4. Check learning events after trades:")
        print("      python3 scripts/monitoring/paper_trading_monitor.py --days 1")
        print("")

        return True

    except Exception as e:
        logger.error("deployment_failed", agent_name=agent_name, error=str(e), exc_info=True)
        print(f"\n❌ Deployment failed: {e}")
        return False


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Deploy pilot agent for Week 5 validation")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without deploying")
    args = parser.parse_args()

    try:
        success = deploy_pilot_agent(dry_run=args.dry_run)
        return 0 if success or args.dry_run else 1
    except KeyboardInterrupt:
        print("\n\n⚠️  Deployment cancelled by user")
        return 1
    except Exception as e:
        print(f"\n\n❌ Deployment error: {e}")
        logger.error("deployment_error", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
