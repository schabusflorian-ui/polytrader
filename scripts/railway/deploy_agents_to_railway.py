#!/usr/bin/env python3
"""
Deploy All 11 Agents to Railway Database

This script deploys all 11 agents directly to the Railway PostgreSQL database
so the trading loop can use them for paper trading.

Usage:
    python3 scripts/railway/deploy_agents_to_railway.py
    python3 scripts/railway/deploy_agents_to_railway.py --dry-run
"""

import sys
import os
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.state_manager import AgentStateManager, LifecycleStage, AgentState

setup_logging()
logger = get_logger(__name__)

# Complete agent configuration for all 11 agents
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
    "agent_03": {
        "name": "Arbitrage Specialist",
        "strategies": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"],
            "HIGH_VOLATILITY": ["statistical_arbitrage_strategy"],
            "TRENDING": ["correlation_arbitrage_strategy"],
            "MEAN_REVERTING": ["statistical_arbitrage_strategy"],
        },
        "specialization": "Statistical arbitrage, correlation trading",
    },
    "agent_04": {
        "name": "Information Edge",
        "strategies": ["information_asymmetry_strategy", "whale_following_strategy", "information_flow_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["information_flow_strategy"],
            "HIGH_VOLATILITY": ["information_asymmetry_strategy"],
            "TRENDING": ["whale_following_strategy"],
            "MEAN_REVERTING": ["information_flow_strategy"],
        },
        "specialization": "Information asymmetry, whale analysis",
    },
    "agent_05": {
        "name": "Timing Master",
        "strategies": ["temporal_pattern_strategy", "optimal_timing_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["temporal_pattern_strategy"],
            "HIGH_VOLATILITY": ["optimal_timing_strategy"],
            "TRENDING": ["optimal_timing_strategy"],
            "MEAN_REVERTING": ["temporal_pattern_strategy"],
        },
        "specialization": "Temporal patterns, optimal entry/exit timing",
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
    "agent_07": {
        "name": "Market Efficiency",
        "strategies": ["market_efficiency_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["market_efficiency_strategy"],
            "HIGH_VOLATILITY": ["market_efficiency_strategy"],
            "TRENDING": ["market_efficiency_strategy"],
            "MEAN_REVERTING": ["market_efficiency_strategy"],
        },
        "specialization": "Inefficient markets, bot avoidance",
    },
    "agent_08": {
        "name": "Time Decay / Tail Risk",
        "strategies": ["time_decay_value_strategy", "tail_risk_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["time_decay_value_strategy"],
            "HIGH_VOLATILITY": ["tail_risk_strategy"],
            "TRENDING": ["time_decay_value_strategy"],
            "MEAN_REVERTING": ["time_decay_value_strategy"],
        },
        "specialization": "Time decay, tail risk, asymmetric payoffs",
    },
    "agent_09": {
        "name": "Systematic Portfolio",
        "strategies": ["systematic_risk_parity_strategy", "regime_adaptive_systematic_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["systematic_risk_parity_strategy"],
            "HIGH_VOLATILITY": ["regime_adaptive_systematic_strategy"],
            "TRENDING": ["systematic_risk_parity_strategy"],
            "MEAN_REVERTING": ["systematic_risk_parity_strategy"],
        },
        "specialization": "Risk parity, regime adaptation",
    },
    "agent_10": {
        "name": "Technical Execution",
        "strategies": ["technical_pattern_strategy"],
        "capital": 10000,
        "regime_map": {
            "QUIET": ["technical_pattern_strategy"],
            "HIGH_VOLATILITY": ["technical_pattern_strategy"],
            "TRENDING": ["technical_pattern_strategy"],
            "MEAN_REVERTING": ["technical_pattern_strategy"],
        },
        "specialization": "Technical patterns, execution optimization",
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
    """Deploy a single agent to the database."""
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

    if dry_run:
        print("  [DRY RUN - Would deploy]")
        return True

    try:
        # Check if already exists
        existing = state_manager.load_deployment_state(agent_id)

        if existing:
            print(f"  ⚠️  Already deployed - updating...")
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
                current_regime="QUIET",
                regime_strategy_map=config["regime_map"],
                allocated_capital=Decimal(str(config["capital"])),
                initial_capital=Decimal(str(config["capital"])),
                created_at=datetime.now(timezone.utc),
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
    import argparse

    parser = argparse.ArgumentParser(description="Deploy all agents to Railway database")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without deploying")
    args = parser.parse_args()

    # Check for Railway DATABASE_URL
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        print("\n❌ DATABASE_URL not set!")
        print("\nGet it from Railway:")
        print("  railway variables --service data-collection | grep DATABASE_URL")
        print("\nThen run:")
        print("  export DATABASE_URL='<url>'")
        print("  python3 scripts/railway/deploy_agents_to_railway.py")
        return 1

    print("\n" + "="*80)
    print(" " * 20 + "RAILWAY AGENT DEPLOYMENT")
    print(" " * 25 + "ALL 11 AGENTS")
    print("="*80)

    if args.dry_run:
        print("\n🔍 DRY RUN MODE - No changes will be made\n")

    agent_ids = list(AGENT_CONFIGS.keys())
    print(f"\n📋 Deploying {len(agent_ids)} agents to Railway database")

    # Initialize state manager (will use DATABASE_URL from env)
    state_manager = AgentStateManager()

    # Deploy each agent
    results = {}
    for agent_id in sorted(agent_ids):
        success = deploy_agent(agent_id, state_manager, dry_run=args.dry_run)
        results[agent_id] = success

    # Summary
    print("\n" + "="*80)
    print(" " * 30 + "DEPLOYMENT SUMMARY")
    print("="*80)

    successful = [a for a, success in results.items() if success]
    failed = [a for a, success in results.items() if not success]

    print(f"\n✅ Successful: {len(successful)}/{len(agent_ids)}")
    total_capital = 0
    total_strategies = 0
    for agent_id in sorted(successful):
        config = AGENT_CONFIGS[agent_id]
        total_capital += config['capital']
        total_strategies += len(config['strategies'])
        print(f"   • {agent_id} ({config['name']}): {len(config['strategies'])} strategies, ${config['capital']:,.2f}")

    print(f"\n📊 Portfolio Summary:")
    print(f"   Total agents: {len(successful)}")
    print(f"   Total strategies: {total_strategies}")
    print(f"   Total capital: ${total_capital:,.2f}")

    if failed:
        print(f"\n❌ Failed: {len(failed)}")
        for agent_id in failed:
            print(f"   • {agent_id}")

    if not args.dry_run and successful:
        print("\n" + "="*80)
        print(" " * 30 + "NEXT STEPS")
        print("="*80)

        print("\n✅ Agents deployed to Railway database!")
        print("\nThe trading loop will now:")
        print("  • Use all 11 agents for signal generation")
        print("  • Operate in PAPER mode (zero real money)")
        print("  • Capture trade outcomes for learning")
        print("  • Switch strategies based on market regime")

        print("\n📊 Monitor with:")
        print("  railway logs --service trading-loop")
        print("  railway logs --service data-collection")

        print("\n" + "="*80)
        print(f"✅ {len(successful)} agents ready for paper trading on Railway")
        print(f"💰 ${total_capital:,.2f} total capital allocated")
        print(f"📊 {total_strategies} strategies across {len(successful)} agents")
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
