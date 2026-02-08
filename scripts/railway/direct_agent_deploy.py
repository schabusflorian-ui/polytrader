#!/usr/bin/env python3
"""
Directly deploy all 11 agents to Railway database.
Run via: railway run -s data-collection python scripts/railway/direct_agent_deploy.py
"""
import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from polytrader.agents.state_manager import AgentStateManager, AgentDeploymentState, LifecycleStage
from polytrader.core.storage.postgres_store import PostgresStore


# All 11 agents configuration
AGENTS = [
    {
        "agent_name": "agent_01",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["value_based_market_selection", "clear_win_detection"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["value_based_market_selection", "clear_win_detection"],
            "HIGH_VOLATILITY": ["clear_win_detection"],
            "MEAN_REVERTING": ["value_based_market_selection"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_02",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["sentiment_mean_reversion_enhanced", "contrarian_enhanced", "whale_following_enhanced"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["sentiment_mean_reversion_enhanced"],
            "HIGH_VOLATILITY": ["contrarian_enhanced"],
            "TRENDING": ["whale_following_enhanced"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_03",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"],
            "HIGH_VOLATILITY": ["statistical_arbitrage_strategy"],
            "TRENDING": ["correlation_arbitrage_strategy"],
            "MEAN_REVERTING": ["statistical_arbitrage_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_04",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["information_asymmetry_strategy", "whale_following_strategy", "information_flow_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["information_flow_strategy"],
            "HIGH_VOLATILITY": ["information_asymmetry_strategy"],
            "TRENDING": ["whale_following_strategy"],
            "MEAN_REVERTING": ["information_flow_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_05",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["temporal_pattern_strategy", "optimal_timing_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["temporal_pattern_strategy"],
            "HIGH_VOLATILITY": ["optimal_timing_strategy"],
            "TRENDING": ["optimal_timing_strategy"],
            "MEAN_REVERTING": ["temporal_pattern_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_06",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["orderflow_strategy", "spread_capture_strategy", "liquidity_farming_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "HIGH_VOLATILITY": ["orderflow_strategy"],
            "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy"],
            "TRENDING": ["orderflow_strategy"],
            "MEAN_REVERTING": ["spread_capture_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_07",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["market_efficiency_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["market_efficiency_strategy"],
            "HIGH_VOLATILITY": ["market_efficiency_strategy"],
            "TRENDING": ["market_efficiency_strategy"],
            "MEAN_REVERTING": ["market_efficiency_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_08",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["time_decay_value_strategy", "tail_risk_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["time_decay_value_strategy"],
            "HIGH_VOLATILITY": ["tail_risk_strategy"],
            "TRENDING": ["time_decay_value_strategy"],
            "MEAN_REVERTING": ["time_decay_value_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_09",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["systematic_risk_parity_strategy", "regime_adaptive_systematic_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["systematic_risk_parity_strategy"],
            "HIGH_VOLATILITY": ["regime_adaptive_systematic_strategy"],
            "TRENDING": ["systematic_risk_parity_strategy"],
            "MEAN_REVERTING": ["systematic_risk_parity_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_10",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["technical_pattern_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "QUIET": ["technical_pattern_strategy"],
            "HIGH_VOLATILITY": ["technical_pattern_strategy"],
            "TRENDING": ["technical_pattern_strategy"],
            "MEAN_REVERTING": ["technical_pattern_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    },
    {
        "agent_name": "agent_15",
        "agent_version": "1.0.0",
        "deployment_mode": "paper",
        "lifecycle_stage": LifecycleStage.PAPER,
        "active_strategy_names": ["imbalance_reversion_strategy", "informed_flow_strategy"],
        "current_regime": "QUIET",
        "regime_strategy_map": {
            "HIGH_VOLATILITY": ["informed_flow_strategy"],
            "QUIET": ["imbalance_reversion_strategy"],
            "TRENDING": ["informed_flow_strategy"],
            "MEAN_REVERTING": ["imbalance_reversion_strategy"]
        },
        "allocated_capital": 10000,
        "initial_capital": 10000,
        "max_drawdown_trigger": 20.0,
        "current_drawdown_pct": 0.0
    }
]


def main():
    print("=" * 70)
    print("  DIRECT AGENT DEPLOYMENT TO RAILWAY DATABASE")
    print("=" * 70)
    print()

    # Check DATABASE_URL
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        return 1

    # Initialize storage and state manager
    print("Connecting to database...")
    store = PostgresStore(database_url)
    state_manager = AgentStateManager(store)
    print("✅ Connected")
    print()

    # Deploy all agents
    deployed = 0
    errors = 0

    for agent_config in AGENTS:
        agent_name = agent_config["agent_name"]
        print(f"Deploying {agent_name}...", end=" ", flush=True)

        try:
            # Create AgentDeploymentState object
            state = AgentDeploymentState(**agent_config)

            # Save to database
            state_manager.save_agent_state(state)

            print("✅")
            deployed += 1
        except Exception as e:
            print(f"❌ Error: {e}")
            errors += 1

    print()
    print("=" * 70)
    print(f"Deployment complete: {deployed} agents deployed, {errors} errors")
    print("=" * 70)

    # Verify deployment
    print()
    print("Verifying deployment...")
    all_agents = state_manager.list_agents()
    print(f"✅ Found {len(all_agents)} agents in database")

    for agent in all_agents:
        print(f"  - {agent.agent_name}: {agent.lifecycle_stage.value}, {len(agent.active_strategy_names)} strategies")

    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
