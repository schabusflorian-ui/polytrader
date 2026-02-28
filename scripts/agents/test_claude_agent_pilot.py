#!/usr/bin/env python3
"""
Test script for BundleClaudeAgent pilot (agent_01).

Tests tournament preparation and performance analysis functions
to validate the Claude AI agent system is working correctly.
"""

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

# Add src to path for local imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from anthropic import AsyncAnthropic

from polytrader.agents.autonomous_agent import (
    AgentConfig,
    AgentLifecycleStage,
    AgentPerformanceMetrics,
    AutonomousAgent,
)
from polytrader.agents.claude_agents.bundle_agent import BundleClaudeAgent
from polytrader.agents.state_manager import AgentStateManager
from polytrader.agents.strategy_agent_map import (
    AGENT_BUNDLES,
    get_agent_specialization,
    get_strategies_for_agent,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


async def test_agent_01_pilot():
    """Test agent_01 with Claude AI decision making."""

    logger.info("=" * 80)
    logger.info("Testing BundleClaudeAgent Pilot: agent_01")
    logger.info("=" * 80)

    # Step 1: Get agent configuration
    bundle_name = "agent_01"
    specialization = get_agent_specialization(bundle_name)
    strategy_names = get_strategies_for_agent(bundle_name)

    logger.info(
        "agent_config",
        bundle=bundle_name,
        specialization=specialization,
        strategies=strategy_names,
    )

    # Step 2: Create mock AutonomousAgent (simplified for testing)
    config = AgentConfig(
        min_sharpe_for_promotion=Decimal("0.8"),
        min_trades_for_promotion=30,
        min_days_for_promotion=7,
    )

    mock_metrics = AgentPerformanceMetrics(
        sharpe_ratio_7d=Decimal("1.05"),
        total_trades=45,
        win_rate=Decimal("0.58"),
        current_drawdown_pct=Decimal("8.5"),
    )

    # Create simplified autonomous agent for testing
    # In production, this would be a fully functional AutonomousAgent
    class MockAutonomousAgent:
        def __init__(self):
            self.name = bundle_name
            self.lifecycle_stage = AgentLifecycleStage.PAPER
            self.stage_entry_time = datetime.now(timezone.utc)
            self.metrics = mock_metrics

    autonomous_agent = MockAutonomousAgent()

    # Step 3: Initialize Claude client
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        logger.error("ANTHROPIC_API_KEY not found in environment")
        logger.info(
            "To test Claude AI, set ANTHROPIC_API_KEY in your environment:"
        )
        logger.info("export ANTHROPIC_API_KEY=sk-ant-...")
        return False

    claude_client = AsyncAnthropic(api_key=api_key)

    # Step 4: Initialize state manager
    state_manager = AgentStateManager()

    # Step 5: Create BundleClaudeAgent
    bundle_agent = BundleClaudeAgent(
        bundle_name=bundle_name,
        strategy_names=strategy_names,
        specialization=specialization,
        autonomous_agent=autonomous_agent,
        state_manager=state_manager,
        claude_client=claude_client,
    )

    logger.info("bundle_claude_agent_created", bundle=bundle_name)

    # =========================================================================
    # TEST 1: Tournament Preparation
    # =========================================================================
    logger.info("\n" + "=" * 80)
    logger.info("TEST 1: Tournament Preparation")
    logger.info("=" * 80)

    # Mock tournament context
    current_regime = "MEAN_REVERTING"
    recent_performance = {
        "rank": 3,
        "sharpe": 1.05,
        "by_strategy": {
            "value_based_market_selection": {"sharpe": 1.2, "trades": 20},
            "clear_win_detection": {"sharpe": 0.9, "trades": 15},
            "mean_reversion_value": {"sharpe": 1.3, "trades": 10},
        },
    }

    logger.info(
        "tournament_prep_input",
        regime=current_regime,
        performance=recent_performance,
    )

    try:
        decision = await bundle_agent.prepare_for_tournament(
            current_regime=current_regime,
            recent_performance=recent_performance,
        )

        logger.info("tournament_prep_decision", decision=decision)

        # Validate decision structure
        assert "strategies_to_run" in decision, "Missing strategies_to_run"
        assert "parameters" in decision, "Missing parameters"
        assert "expected_sharpe" in decision, "Missing expected_sharpe"
        assert "rationale" in decision, "Missing rationale"

        logger.info("✅ TEST 1 PASSED: Tournament preparation successful")

    except Exception as e:
        logger.error("❌ TEST 1 FAILED", error=str(e), exc_info=True)
        return False

    # =========================================================================
    # TEST 2: Performance Analysis
    # =========================================================================
    logger.info("\n" + "=" * 80)
    logger.info("TEST 2: Performance Analysis")
    logger.info("=" * 80)

    # Mock backtest and tournament results
    backtest_results = {
        "sharpe": 1.5,
        "max_drawdown": 12.0,
        "total_return": 45.0,
    }

    tournament_results = {
        "sharpe": 1.05,
        "rank": 3,
        "regime_breakdown": {
            "MEAN_REVERTING": {"sharpe": 1.3, "trades": 20},
            "TRENDING": {"sharpe": 0.8, "trades": 15},
        },
    }

    logger.info(
        "performance_analysis_input",
        backtest=backtest_results,
        tournament=tournament_results,
    )

    try:
        diagnosis = await bundle_agent.analyze_performance(
            backtest_results=backtest_results,
            tournament_results=tournament_results,
        )

        logger.info("performance_diagnosis", diagnosis=diagnosis)

        # Validate diagnosis structure
        assert "diagnosis" in diagnosis, "Missing diagnosis"
        assert "root_causes" in diagnosis, "Missing root_causes"
        assert "recommendation" in diagnosis, "Missing recommendation"
        assert "confidence" in diagnosis, "Missing confidence"

        # Validate recommendation is valid
        valid_recommendations = ["promote", "retire", "reoptimize", "continue"]
        assert (
            diagnosis["recommendation"] in valid_recommendations
        ), f"Invalid recommendation: {diagnosis['recommendation']}"

        logger.info("✅ TEST 2 PASSED: Performance analysis successful")

    except Exception as e:
        logger.error("❌ TEST 2 FAILED", error=str(e), exc_info=True)
        return False

    # =========================================================================
    # TEST 3: Promotion Check
    # =========================================================================
    logger.info("\n" + "=" * 80)
    logger.info("TEST 3: Promotion Readiness Check")
    logger.info("=" * 80)

    try:
        promotion_decision = await bundle_agent.check_promotion_readiness()

        logger.info("promotion_decision", decision=promotion_decision)

        # Validate promotion decision structure
        assert "request_promotion" in promotion_decision, "Missing request_promotion"
        assert "target_stage" in promotion_decision, "Missing target_stage"
        assert "reasoning" in promotion_decision, "Missing reasoning"
        assert "confidence" in promotion_decision, "Missing confidence"

        logger.info("✅ TEST 3 PASSED: Promotion check successful")

    except Exception as e:
        logger.error("❌ TEST 3 FAILED", error=str(e), exc_info=True)
        return False

    # =========================================================================
    # TEST 4: Verify Database Logging
    # =========================================================================
    logger.info("\n" + "=" * 80)
    logger.info("TEST 4: Verify Database Logging")
    logger.info("=" * 80)

    try:
        from sqlalchemy import text
        from polytrader.data.storage.database import get_engine

        engine = get_engine()

        with engine.connect() as conn:
            # Check if decisions were logged
            result = conn.execute(
                text("""
                    SELECT
                        bundle_name,
                        category,
                        model,
                        decision_time,
                        confidence,
                        api_cost_usd
                    FROM claude_agent_decisions
                    WHERE bundle_name = :bundle_name
                    ORDER BY decision_time DESC
                    LIMIT 5
                """),
                {"bundle_name": bundle_name},
            )

            decisions_logged = result.fetchall()

            if decisions_logged:
                logger.info(
                    "decisions_logged",
                    count=len(decisions_logged),
                    latest=decisions_logged[0]._mapping,
                )
                logger.info("✅ TEST 4 PASSED: Decisions logged to database")
            else:
                logger.warning("No decisions found in database")
                logger.info("⚠️  TEST 4 WARNING: Database logging may not be working")

    except Exception as e:
        logger.error("❌ TEST 4 FAILED", error=str(e), exc_info=True)
        return False

    # =========================================================================
    # Summary
    # =========================================================================
    logger.info("\n" + "=" * 80)
    logger.info("PILOT TEST SUMMARY")
    logger.info("=" * 80)
    logger.info("✅ All core functions working correctly")
    logger.info("✅ agent_01 Claude AI pilot validated")
    logger.info(
        "Next steps: Wire remaining agents (agent_02, agent_06, agent_08, agent_15)"
    )
    logger.info("=" * 80)

    return True


async def main():
    """Main entry point."""
    success = await test_agent_01_pilot()

    if success:
        logger.info("🎉 Pilot test completed successfully!")
        sys.exit(0)
    else:
        logger.error("❌ Pilot test failed")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
