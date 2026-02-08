#!/usr/bin/env python3
"""
Deploy All Agents for Week 5 Self-Learning Validation

Deploys multiple agents to the database for paper trading with learning enabled.

Usage:
    python3 scripts/deployment/deploy_all_week5_agents.py
    python3 scripts/deployment/deploy_all_week5_agents.py --dry-run
    python3 scripts/deployment/deploy_all_week5_agents.py --agents agent_01,agent_06,agent_15
"""

import sys
from pathlib import Path
from datetime import datetime
from decimal import Decimal
import argparse

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.state_manager import AgentStateManager, LifecycleStage, AgentState

setup_logging()
logger = get_logger(__name__)


# Agent configurations
AGENT_CONFIGS = {
    "agent_01": {
        "name": "Value Hunter",
        "strategies": ["value_based_market_selection", "clear_win_detection"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["value_based_market_selection", "clear_win_detection"],
            "HIGH_VOLATILITY": ["clear_win_detection"],
            "MEAN_REVERTING": ["value_based_market_selection"],
        },
        "specialization": "Illiquid markets, mispricing detection",
    },
    "agent_02": {
        "name": "Sentiment Trader",
        "strategies": ["sentiment_mean_reversion_enhanced", "contrarian_enhanced", "whale_following_enhanced"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["sentiment_mean_reversion_enhanced"],
            "HIGH_VOLATILITY": ["contrarian_enhanced"],
            "TRENDING": ["whale_following_enhanced"],
        },
        "specialization": "Sentiment analysis, whale tracking",
    },
    "agent_06": {
        "name": "Market Maker",
        "strategies": ["orderflow_strategy", "spread_capture_strategy", "liquidity_farming_strategy"],
        "capital": 10000,
        "regime_map": {
            "HIGH_VOLATILITY": ["orderflow_strategy"],
            "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy"],
            "TRENDING": ["orderflow_strategy"],
            "MEAN_REVERTING": ["spread_capture_strategy"],
        },
        "specialization": "Market making, orderbook intelligence",
    },
    "agent_15": {
        "name": "Microstructure",
        "strategies": ["imbalance_reversion_strategy", "informed_flow_strategy"],
        "capital": 10000,
        "regime_map": {
            "HIGH_VOLATILITY": ["informed_flow_strategy"],
            "QUIET": ["imbalance_reversion_strategy"],
            "TRENDING": ["informed_flow_strategy"],
            "MEAN_REVERTING": ["imbalance_reversion_strategy"],
        },
        "specialization": "Microstructure signals, informed flow",
    },
}


def deploy_agent(agent_id: str, state_manager: AgentStateManager, dry_run: bool = False):
    """Deploy a single agent to the database.

    Args:
        agent_id: Agent identifier (e.g., "agent_01")
        state_manager: AgentStateManager instance
        dry_run: If True, print what would be done without deploying
    """
    if agent_id not in AGENT_CONFIGS:
        logger.error(f"Unknown agent: {agent_id}")
        return False

    config = AGENT_CONFIGS[agent_id]

    print(f"\n{'='*70}")
    print(f"  {agent_id.upper()}: {config['name']}")
    print(f"{'='*70}")
    print(f"  Specialization: {config['specialization']}")
    print(f"  Capital: ${config['capital']:,.2f}")
    print(f"  Strategies: {len(config['strategies'])}")
    for strategy in config['strategies']:
        print(f"    - {strategy}")
    print(f"  Regime Strategies:")
    for regime, strategies in config['regime_map'].items():
        print(f"    {regime}: {', '.join(strategies)}")

    if dry_run:
        print("  [DRY RUN - Would deploy]")
        return True

    try:
        # Check if already exists
        existing = state_manager.load_deployment_state(agent_id)

        if existing:
            print(f"  ⚠️  Agent {agent_id} already deployed - updating...")
            state_manager.update_deployment_state(
                agent_name=agent_id,
                updates={
                    "lifecycle_stage": "PAPER",
                    "active_strategy_names": config["strategies"],
                    "regime_strategy_map": config["regime_map"],
                    "allocated_capital": Decimal(str(config["capital"])),
                },
            )
            print(f"  ✅ Updated successfully")
        else:
            # Create new deployment
            agent_state = AgentState(
                agent_name=agent_id,
                agent_version="1.0.0",
                lifecycle_stage=LifecycleStage.PAPER,
                deployment_mode="paper",
                active_strategy_names=config["strategies"],
                current_regime="QUIET",  # Default starting regime
                regime_strategy_map=config["regime_map"],
                allocated_capital=Decimal(str(config["capital"])),
                initial_capital=Decimal(str(config["capital"])),
                created_at=datetime.utcnow(),
            )

            state_manager.save_agent_state(agent_state)
            print(f"  ✅ Deployed successfully")

        # Verify
        deployed = state_manager.load_deployment_state(agent_id)
        if deployed:
            print(f"  ✅ Verified in database")
        else:
            print(f"  ❌ Verification failed")
            return False

        return True

    except Exception as e:
        logger.error(f"deployment_failed", agent=agent_id, error=str(e), exc_info=True)
        print(f"  ❌ Deployment failed: {e}")
        return False


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Deploy all agents for Week 5 validation")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without deploying")
    parser.add_argument("--agents", type=str, help="Comma-separated agent IDs (e.g., agent_01,agent_06)")
    args = parser.parse_args()

    print("\n" + "="*80)
    print(" " * 25 + "WEEK 5 MULTI-AGENT DEPLOYMENT")
    print("="*80)

    if args.dry_run:
        print("\n🔍 DRY RUN MODE - No changes will be made\n")

    # Determine which agents to deploy
    if args.agents:
        agent_ids = [a.strip() for a in args.agents.split(",")]
    else:
        agent_ids = list(AGENT_CONFIGS.keys())

    print(f"\n📋 Deploying {len(agent_ids)} agents: {', '.join(agent_ids)}")

    # Initialize state manager
    state_manager = AgentStateManager()

    # Deploy each agent
    results = {}
    for agent_id in agent_ids:
        success = deploy_agent(agent_id, state_manager, dry_run=args.dry_run)
        results[agent_id] = success

    # Summary
    print("\n" + "="*80)
    print(" " * 30 + "DEPLOYMENT SUMMARY")
    print("="*80)

    successful = [a for a, success in results.items() if success]
    failed = [a for a, success in results.items() if not success]

    print(f"\n✅ Successful: {len(successful)}/{len(agent_ids)}")
    for agent_id in successful:
        config = AGENT_CONFIGS[agent_id]
        print(f"   • {agent_id} ({config['name']}) - ${config['capital']:,.2f} capital")

    if failed:
        print(f"\n❌ Failed: {len(failed)}")
        for agent_id in failed:
            print(f"   • {agent_id}")

    if not args.dry_run and successful:
        print("\n" + "="*80)
        print(" " * 25 + "NEXT STEPS")
        print("="*80)

        print("\n1️⃣  Configure Hourly Learning Checks:")
        print("   crontab -e")
        print("   # Add: 0 * * * * cd ~/polytrader && python3 scripts/learning/run_learning_checks.py")

        print("\n2️⃣  Start Paper Trading:")
        print("   python3 scripts/core/deploy/deploy_all_agents_paper_trading.py --duration-minutes 480 --capital 10000")

        print("\n3️⃣  Monitor Learning System:")
        print("   # Live dashboard")
        print("   python3 scripts/monitoring/paper_trading_monitor.py --live")
        print("")
        print("   # Daily summary")
        print("   python3 scripts/monitoring/paper_trading_monitor.py --days 1")

        print("\n4️⃣  Check Agent Status:")
        print("   python3 -c \"from polytrader.agents.state_manager import AgentStateManager; mgr = AgentStateManager(); print(f'Deployed: {mgr.list_all_agents()}')\"")

        print("\n" + "="*80)
        print(f"✅ {len(successful)} agents ready for paper trading validation")
        print("="*80 + "\n")

    return 0 if not failed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n⚠️  Deployment cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Deployment error: {e}")
        logger.error("deployment_error", error=str(e), exc_info=True)
        sys.exit(1)
