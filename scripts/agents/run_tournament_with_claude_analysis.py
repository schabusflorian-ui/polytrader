"""
Run Agent Tournament with Claude AI Post-Analysis.

This script:
1. Runs agent bundle tournament
2. Uses Claude AI to analyze each bundle's performance
3. Makes recommendations (promote/retire/reoptimize/continue)
4. Stores decisions in database

Usage:
    # Test mode (2 bundles, 1 day, with Claude analysis)
    export ANTHROPIC_API_KEY="your-key"
    python scripts/agents/run_tournament_with_claude_analysis.py --test

    # Quick tournament (3 days)
    python scripts/agents/run_tournament_with_claude_analysis.py --quick

    # Full tournament (7 days)
    python scripts/agents/run_tournament_with_claude_analysis.py
"""

import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from anthropic import AsyncAnthropic

from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.agents.claude_agents import BundleClaudeAgent
from polytrader.agents.state_manager import get_state_manager
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

# Import tournament runner
sys.path.insert(0, str(Path(__file__).parent.parent / "backtest"))
from agent_tournament import AGENT_BUNDLES, run_agent_tournament

logger = get_logger(__name__)


async def analyze_bundle_performance(
    bundle_agent: BundleClaudeAgent,
    tournament_result: dict,
    bundle_score: dict,
) -> dict:
    """Use Claude to analyze a bundle's tournament performance.

    Args:
        bundle_agent: BundleClaudeAgent instance.
        tournament_result: Full tournament results.
        bundle_score: This bundle's score from leaderboard.

    Returns:
        Claude's performance analysis and recommendation.
    """
    logger.info(
        "analyzing_bundle_performance",
        bundle=bundle_agent.bundle_name,
        rank=bundle_score["rank"],
    )

    # Prepare performance data
    backtest_results = {
        "sharpe": bundle_score["sharpe_ratio"],
        "max_drawdown": bundle_score["max_drawdown_pct"],
        "win_rate": bundle_score["win_rate"],
        "total_trades": bundle_score["total_trades"],
        "total_return_pct": bundle_score["total_return_pct"],
    }

    tournament_results = {
        "rank": bundle_score["rank"],
        "sharpe": bundle_score["sharpe_ratio"],
        "composite_score": bundle_score["composite_score"],
        "num_successful": bundle_score["num_successful"],
        "num_failed": bundle_score["num_failed"],
        "strategy_breakdown": bundle_score["strategy_breakdown"],
    }

    # Ask Claude to analyze
    diagnosis = await bundle_agent.analyze_performance(
        backtest_results=backtest_results,
        tournament_results=tournament_results,
    )

    logger.info(
        "bundle_analysis_complete",
        bundle=bundle_agent.bundle_name,
        recommendation=diagnosis.get("recommendation"),
        confidence=diagnosis.get("confidence"),
    )

    return diagnosis


async def run_tournament_with_analysis(
    test_mode: bool = False,
    quick_mode: bool = False,
) -> None:
    """Run tournament and analyze results with Claude.

    Args:
        test_mode: If True, run test mode (2 bundles, 1 day).
        quick_mode: If True, run quick mode (3 days).
    """
    logger.info("starting_tournament_with_claude_analysis")

    # Check for API key
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        logger.error("ANTHROPIC_API_KEY environment variable not set")
        raise ValueError("ANTHROPIC_API_KEY required for Claude analysis")

    # Initialize Claude client
    claude_client = AsyncAnthropic(api_key=api_key)

    # Get registries
    strategy_registry = get_default_registry()
    agent_registry = get_autonomous_agent_registry()
    state_manager = get_state_manager()

    # Run tournament
    print("\n" + "=" * 80)
    print("STEP 1: RUN AGENT TOURNAMENT")
    print("=" * 80)

    tournament_result = run_agent_tournament(
        test_mode=test_mode,
        quick_mode=quick_mode,
    )

    # Analyze each bundle with Claude
    print("\n" + "=" * 80)
    print("STEP 2: CLAUDE AI POST-TOURNAMENT ANALYSIS")
    print("=" * 80)

    # Create BundleClaudeAgent for each bundle in results
    analyses = {}

    for bundle_score in tournament_result.leaderboard:
        bundle_name = bundle_score["bundle_name"]
        specialization, strategy_names = AGENT_BUNDLES[bundle_name]

        print(f"\n🤖 Analyzing {bundle_name} ({specialization})...")

        # Load or create autonomous agent
        autonomous_agent = agent_registry.load_agent(
            agent_name=f"{bundle_name}_autonomous",
            strategy_names=strategy_names,
        )

        if not autonomous_agent:
            logger.warning(
                "autonomous_agent_not_found",
                bundle=bundle_name,
                message="Creating placeholder agent for analysis",
            )
            # Create placeholder (won't be used for trading, just for Claude analysis)
            from decimal import Decimal

            from polytrader.agents.autonomous_agent import (
                AgentConfig,
                AgentLifecycleStage,
            )

            autonomous_agent = agent_registry.register_agent(
                name=f"{bundle_name}_autonomous",
                version="1.0.0",
                strategy_names=strategy_names,
                initial_capital=Decimal("10000"),
                lifecycle_stage=AgentLifecycleStage.TRAINING,
            )

        # Create BundleClaudeAgent
        bundle_agent = BundleClaudeAgent(
            bundle_name=bundle_name,
            strategy_names=strategy_names,
            specialization=specialization,
            autonomous_agent=autonomous_agent,
            state_manager=state_manager,
            claude_client=claude_client,
        )

        # Analyze performance
        diagnosis = await analyze_bundle_performance(
            bundle_agent=bundle_agent,
            tournament_result=tournament_result.__dict__,
            bundle_score=bundle_score,
        )

        analyses[bundle_name] = diagnosis

        # Print summary
        print(
            f"  Recommendation: {diagnosis.get('recommendation', 'N/A').upper()}"
        )
        print(f"  Confidence: {diagnosis.get('confidence', 0):.2f}")
        print(f"  Root Causes: {', '.join(diagnosis.get('root_causes', []))}")
        print(f"  Reasoning: {diagnosis.get('reasoning', 'N/A')[:200]}...")

    # Print final summary
    print("\n" + "=" * 80)
    print("TOURNAMENT + CLAUDE ANALYSIS COMPLETE")
    print("=" * 80)

    print("\n📊 RECOMMENDATIONS BY BUNDLE:")
    for bundle_score in tournament_result.leaderboard:
        bundle_name = bundle_score["bundle_name"]
        diagnosis = analyses[bundle_name]
        print(
            f"  {bundle_score['rank']}. {bundle_name}: {diagnosis.get('recommendation', 'N/A').upper()} "
            f"(confidence: {diagnosis.get('confidence', 0):.2f})"
        )

    # Count recommendations
    recommendations = [d.get("recommendation") for d in analyses.values()]
    promote_count = recommendations.count("promote")
    retire_count = recommendations.count("retire")
    reoptimize_count = recommendations.count("reoptimize")
    continue_count = recommendations.count("continue")

    print(f"\n📈 Summary:")
    print(f"  Promote: {promote_count}")
    print(f"  Reoptimize: {reoptimize_count}")
    print(f"  Continue: {continue_count}")
    print(f"  Retire: {retire_count}")

    # Save extended results with Claude analysis
    extended_results = {
        "tournament": tournament_result.__dict__,
        "claude_analyses": analyses,
    }

    output_path = "reports/tournament_with_claude_analysis.json"
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(extended_results, f, indent=2, default=str)

    print(f"\n✅ Extended results saved to {output_path}")

    logger.info(
        "tournament_analysis_complete",
        tournament_id=tournament_result.tournament_id,
        promote_count=promote_count,
        retire_count=retire_count,
    )


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Run Agent Tournament with Claude Analysis"
    )
    parser.add_argument(
        "--test", action="store_true", help="Test mode (2 bundles, 1 day)"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick mode (all bundles, 3 days)"
    )

    args = parser.parse_args()

    # Run async tournament
    asyncio.run(
        run_tournament_with_analysis(
            test_mode=args.test,
            quick_mode=args.quick,
        )
    )


if __name__ == "__main__":
    main()
