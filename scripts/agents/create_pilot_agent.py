"""
Create and test pilot Claude agent (agent_01: Value Hunter).

This script demonstrates how to instantiate and test a BundleClaudeAgent
for the Value Hunter bundle.
"""

import asyncio
import os
from decimal import Decimal

from anthropic import AsyncAnthropic

from polytrader.agents.autonomous_agent import AutonomousAgent, AgentConfig, AgentLifecycleStage
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.claude_agents import BundleClaudeAgent
from polytrader.agents.state_manager import get_state_manager
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

logger = get_logger(__name__)


async def create_pilot_agent():
    """Create pilot agent_01 (Value Hunter) with Claude AI integration."""

    # Get registries
    strategy_registry = get_default_registry()
    agent_registry = get_autonomous_agent_registry(total_capital=Decimal("100000"))
    state_manager = get_state_manager()

    # Initialize Anthropic client
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        logger.error("ANTHROPIC_API_KEY environment variable not set")
        raise ValueError("ANTHROPIC_API_KEY required for Claude integration")

    claude_client = AsyncAnthropic(api_key=api_key)

    # Define agent_01 strategies (Value Hunter)
    strategy_names = [
        "value_based_market_selection",
        "clear_win_detection",
        "mean_reversion_value",
        "momentum_value",
        "time_decay_value",
    ]

    # Create or load autonomous agent
    try:
        autonomous_agent = agent_registry.load_agent(
            agent_name="agent_01_value_hunter",
            strategy_names=strategy_names,
            config=AgentConfig(
                min_signal_strength=0.6,
                max_positions=5,
                max_position_size=Decimal("1000"),
                max_drawdown_threshold=Decimal("0.15"),
            ),
        )

        if autonomous_agent:
            logger.info("loaded_existing_agent_01", agent="agent_01_value_hunter")
        else:
            # Register new agent
            logger.info("registering_new_agent_01")
            autonomous_agent = agent_registry.register_agent(
                name="agent_01_value_hunter",
                version="1.0.0",
                strategy_names=strategy_names,
                initial_capital=Decimal("10000"),
                lifecycle_stage=AgentLifecycleStage.TRAINING,
                config=AgentConfig(
                    min_signal_strength=0.6,
                    max_positions=5,
                    max_position_size=Decimal("1000"),
                    max_drawdown_threshold=Decimal("0.15"),
                ),
            )
    except Exception as e:
        logger.error("agent_creation_failed", error=str(e))
        raise

    # Create BundleClaudeAgent
    bundle_agent = BundleClaudeAgent(
        bundle_name="agent_01",
        strategy_names=strategy_names,
        specialization="value-based",
        autonomous_agent=autonomous_agent,
        state_manager=state_manager,
        claude_client=claude_client,
    )

    logger.info(
        "bundle_claude_agent_created",
        bundle="agent_01",
        specialization="value-based",
        num_strategies=len(strategy_names),
    )

    return bundle_agent, autonomous_agent


async def test_tournament_preparation(bundle_agent: BundleClaudeAgent):
    """Test tournament preparation decision making."""

    logger.info("testing_tournament_preparation")

    # Simulate recent performance data
    recent_performance = {
        "rank": 5,
        "sharpe": 0.8,
        "by_strategy": {
            "value_based_market_selection": {"sharpe": 0.9, "trades": 15},
            "clear_win_detection": {"sharpe": 1.2, "trades": 8},
            "mean_reversion_value": {"sharpe": 0.5, "trades": 20},
            "momentum_value": {"sharpe": 0.6, "trades": 12},
            "time_decay_value": {"sharpe": 0.7, "trades": 10},
        },
    }

    # Ask Claude to prepare for tournament
    decision = await bundle_agent.prepare_for_tournament(
        current_regime="MEAN_REVERTING",
        recent_performance=recent_performance,
    )

    logger.info(
        "tournament_prep_result",
        strategies_to_run=decision.get("strategies_to_run"),
        expected_sharpe=decision.get("expected_sharpe"),
        rationale=decision.get("rationale"),
    )

    return decision


async def test_performance_analysis(bundle_agent: BundleClaudeAgent):
    """Test performance analysis and recommendations."""

    logger.info("testing_performance_analysis")

    # Simulate backtest and tournament results
    backtest_results = {
        "sharpe": 1.5,
        "max_drawdown": 0.10,
        "win_rate": 0.65,
        "total_trades": 45,
    }

    tournament_results = {
        "rank": 3,
        "sharpe": 1.2,
        "regime_breakdown": {
            "HIGH_VOLATILITY": {"sharpe": 0.8},
            "MEAN_REVERTING": {"sharpe": 1.5},
            "TRENDING": {"sharpe": 1.0},
        },
    }

    # Ask Claude to analyze performance
    diagnosis = await bundle_agent.analyze_performance(
        backtest_results=backtest_results,
        tournament_results=tournament_results,
    )

    logger.info(
        "performance_analysis_result",
        recommendation=diagnosis.get("recommendation"),
        confidence=diagnosis.get("confidence"),
        root_causes=diagnosis.get("root_causes"),
        reasoning=diagnosis.get("reasoning"),
    )

    return diagnosis


async def test_promotion_check(bundle_agent: BundleClaudeAgent):
    """Test promotion readiness check."""

    logger.info("testing_promotion_check")

    # Ask Claude to check promotion readiness
    decision = await bundle_agent.check_promotion_readiness()

    logger.info(
        "promotion_check_result",
        request_promotion=decision.get("request_promotion"),
        target_stage=decision.get("target_stage"),
        reasoning=decision.get("reasoning"),
        confidence=decision.get("confidence"),
    )

    return decision


async def main():
    """Run pilot agent tests."""

    logger.info("starting_pilot_agent_test")

    try:
        # Create pilot agent
        bundle_agent, autonomous_agent = await create_pilot_agent()

        # Test tournament preparation
        logger.info("\n" + "=" * 80)
        logger.info("TEST 1: TOURNAMENT PREPARATION")
        logger.info("=" * 80)
        tournament_decision = await test_tournament_preparation(bundle_agent)

        # Test performance analysis
        logger.info("\n" + "=" * 80)
        logger.info("TEST 2: PERFORMANCE ANALYSIS")
        logger.info("=" * 80)
        performance_diagnosis = await test_performance_analysis(bundle_agent)

        # Test promotion check
        logger.info("\n" + "=" * 80)
        logger.info("TEST 3: PROMOTION CHECK")
        logger.info("=" * 80)
        promotion_decision = await test_promotion_check(bundle_agent)

        logger.info("\n" + "=" * 80)
        logger.info("ALL TESTS COMPLETED SUCCESSFULLY")
        logger.info("=" * 80)

        logger.info(
            "test_summary",
            tournament_strategies=len(tournament_decision.get("strategies_to_run", [])),
            performance_recommendation=performance_diagnosis.get("recommendation"),
            promotion_requested=promotion_decision.get("request_promotion"),
        )

    except Exception as e:
        logger.error("pilot_agent_test_failed", error=str(e), exc_info=True)
        raise


if __name__ == "__main__":
    asyncio.run(main())
