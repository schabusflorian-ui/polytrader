#!/usr/bin/env python3
"""
Example: Create and Monitor an Autonomous Agent

This script demonstrates the complete workflow:
1. Create an agent with strategies
2. Register it with the system
3. Monitor its performance
4. Check for promotion/retirement
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentLifecycleStage,
    AgentConfig,
)
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.governance import AgentGovernance
from polytrader.agents.circuit_breaker import AgentCircuitBreaker
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderflowStrategy
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import (
    StatisticalArbitrageStrategy,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def create_agent(agent_name: str = "example_agent_001"):
    """Create and register a new agent."""
    logger.info(f"Creating agent: {agent_name}")

    # Create agent with multiple strategies
    agent = AutonomousAgent(
        name=agent_name,
        version="1.0.0",
        strategies=[
            OrderflowStrategy(),
            StatisticalArbitrageStrategy(),
        ],
        initial_capital=Decimal("10000"),
        lifecycle_stage=AgentLifecycleStage.PAPER,  # Start in paper trading
        config=AgentConfig(
            min_signal_strength=0.6,
            max_positions=5,
            max_position_size_pct=0.20,
            enable_regime_switching=True,
        ),
    )

    # Register agent
    registry = get_autonomous_agent_registry()
    registry.register_agent(agent)

    logger.info(f"✅ Agent created and registered")
    logger.info(f"   Stage: {agent.lifecycle_stage.value}")
    logger.info(f"   Capital: ${agent.allocated_capital}")
    logger.info(f"   Strategies: {len(agent.strategies)}")

    return agent


def monitor_agent(agent_name: str):
    """Monitor agent performance and health."""
    logger.info(f"\n{'='*80}")
    logger.info(f"MONITORING AGENT: {agent_name}")
    logger.info(f"{'='*80}\n")

    # Get components
    registry = get_autonomous_agent_registry()
    breaker = AgentCircuitBreaker()
    governance = AgentGovernance(total_capital=Decimal("100000"))

    # Get agent
    agent = registry.get_agent(agent_name)

    if not agent:
        logger.error(f"❌ Agent not found: {agent_name}")
        return

    # Display status
    logger.info("CURRENT STATUS")
    logger.info(f"  Stage: {agent.lifecycle_stage.value}")
    logger.info(f"  Capital: ${agent.allocated_capital}")
    logger.info(f"  Paused: {agent.is_paused}")

    # Display metrics
    logger.info("\nPERFORMANCE METRICS")
    logger.info(f"  Total Trades: {agent.metrics.total_trades}")
    logger.info(f"  Win Rate: {agent.metrics.win_rate:.2%}")
    logger.info(f"  Sharpe (7d): {agent.metrics.sharpe_ratio_7d or 'N/A'}")
    logger.info(
        f"  Current Drawdown: {agent.metrics.current_drawdown_pct}%"
    )
    logger.info(
        f"  Consecutive Losses: {agent.metrics.consecutive_losses}"
    )

    # Check circuit breaker
    logger.info("\nCIRCUIT BREAKER STATUS")
    if breaker.is_breaker_open(agent_name):
        event = breaker.get_open_breaker(agent_name)
        logger.warning(f"⚠️  BREAKER OPEN")
        logger.warning(f"   Trigger: {event.trigger_type.value}")
        logger.warning(f"   Time: {event.trigger_time}")
        logger.warning(f"   Value: {event.trigger_value}")
    else:
        logger.info("✅ No circuit breakers triggered")

    # Check promotion eligibility
    logger.info("\nPROMOTION STATUS")
    is_eligible, reason = agent.check_promotion_eligibility()

    if is_eligible:
        logger.info("✅ Eligible for promotion")

        # Evaluate promotion
        decision = governance.evaluate_promotion(agent)

        if decision.approved:
            logger.info(f"   Can promote: {decision.from_stage.value} → {decision.to_stage.value}")
            logger.info(f"   New capital: ${decision.capital_allocation}")

            # Ask user before promoting
            response = input(
                "\nWould you like to promote this agent now? (y/n): "
            )
            if response.lower() == "y":
                governance.execute_decision(agent, decision)
                logger.info(f"🎉 Agent promoted to {decision.to_stage.value}")
        else:
            logger.warning(f"❌ Promotion not approved: {decision.reason}")
    else:
        logger.info(f"⏳ Not eligible: {reason}")

    # Check retirement conditions
    logger.info("\nRETIREMENT STATUS")
    should_retire, reason = agent.check_retirement_conditions()

    if should_retire:
        logger.warning(f"⚠️  Should retire: {reason}")

        # Evaluate retirement
        decision = governance.evaluate_retirement(agent)

        if decision.approved:
            logger.warning("   Retirement recommended")

            # Ask user before retiring
            response = input(
                "\nWould you like to retire this agent now? (y/n): "
            )
            if response.lower() == "y":
                governance.execute_decision(agent, decision)
                logger.info(f"🛑 Agent retired: {decision.reason}")
    else:
        logger.info("✅ No retirement conditions met")

    logger.info(f"\n{'='*80}\n")


def check_all_agents():
    """Check status of all agents in the system."""
    logger.info(f"\n{'='*80}")
    logger.info("ALL AGENTS STATUS")
    logger.info(f"{'='*80}\n")

    registry = get_autonomous_agent_registry()

    # Get agents by stage
    training = registry.list_agents_by_stage(AgentLifecycleStage.TRAINING)
    paper = registry.list_agents_by_stage(AgentLifecycleStage.PAPER)
    canary = registry.list_agents_by_stage(AgentLifecycleStage.CANARY)
    live = registry.list_agents_by_stage(AgentLifecycleStage.LIVE)
    retired = registry.list_agents_by_stage(AgentLifecycleStage.RETIRED)

    logger.info("AGENTS BY STAGE")
    logger.info(f"  Training: {len(training)}")
    logger.info(f"  Paper: {len(paper)}")
    logger.info(f"  Canary: {len(canary)}")
    logger.info(f"  Live: {len(live)}")
    logger.info(f"  Retired: {len(retired)}")

    # Check all agents
    results = registry.check_all_agents()

    logger.info(f"\nSYSTEM HEALTH")
    logger.info(f"  Total Agents: {results['total_agents']}")
    logger.info(
        f"  Circuit Breakers: {len(results['circuit_breakers'])}"
    )
    logger.info(f"  Promotions Available: {len(results['promotions'])}")
    logger.info(
        f"  Retirements Recommended: {len(results['retirements'])}"
    )

    if results["circuit_breakers"]:
        logger.warning("\n⚠️  CIRCUIT BREAKERS TRIGGERED:")
        for cb in results["circuit_breakers"]:
            logger.warning(
                f"   {cb['agent_name']}: {cb['trigger_type']}"
            )

    logger.info(f"\n{'='*80}\n")


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Create and monitor autonomous agents"
    )
    parser.add_argument(
        "--create",
        type=str,
        metavar="NAME",
        help="Create a new agent with the given name",
    )
    parser.add_argument(
        "--monitor",
        type=str,
        metavar="NAME",
        help="Monitor an existing agent",
    )
    parser.add_argument(
        "--check-all", action="store_true", help="Check all agents"
    )

    args = parser.parse_args()

    if args.create:
        create_agent(args.create)

    if args.monitor:
        monitor_agent(args.monitor)

    if args.check_all:
        check_all_agents()

    if not any([args.create, args.monitor, args.check_all]):
        # No args provided, run interactive demo
        logger.info("🚀 AUTONOMOUS AGENT DEMO\n")
        logger.info("This will create a demo agent and monitor it.\n")

        agent_name = f"demo_agent_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # Create agent
        agent = create_agent(agent_name)

        # Monitor agent
        input("\nPress Enter to see monitoring dashboard...")
        monitor_agent(agent_name)

        # Check all agents
        input("\nPress Enter to see all agents...")
        check_all_agents()

        logger.info("✅ Demo complete!")
        logger.info(f"\nTo monitor this agent later:")
        logger.info(f"  python3 examples/create_and_monitor_agent.py --monitor {agent_name}")


if __name__ == "__main__":
    main()
