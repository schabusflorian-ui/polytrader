#!/usr/bin/env python3
"""
Run Strategy Research Pipeline.

Comprehensive per-strategy research with parameter optimization,
overfitting detection, and false negative analysis.

Usage:
    # Research a single strategy
    python scripts/research/run_strategy_research.py --strategy whale_following_enhanced

    # Research all strategies for an agent
    python scripts/research/run_strategy_research.py --agent agent08

    # Research all strategies
    python scripts/research/run_strategy_research.py --all

    # Custom date range
    python scripts/research/run_strategy_research.py --strategy momentum_reversion \\
        --start 2023-01-01 --end 2025-12-31

    # List available strategies
    python scripts/research/run_strategy_research.py --list
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import argparse
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from polytrader.backtest.research_runner import (
    ResearchConfig,
    StrategyResearchResult,
    StrategyResearchRunner,
    export_research_config,
    export_research_summary,
)
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def list_strategies():
    """List all available strategies grouped by agent."""
    registry = get_default_registry()
    all_strategies = registry.get_all_strategies()

    # Group by agent tag
    agents = defaultdict(list)
    untagged = []

    for meta in all_strategies:
        tags = meta.tags or []
        agent_tags = [t for t in tags if t.startswith("agent")]

        if agent_tags:
            for tag in agent_tags:
                agents[tag].append((meta.name, meta.description or ""))
        else:
            untagged.append((meta.name, meta.description or "", tags))

    print("\n" + "=" * 80)
    print("AVAILABLE STRATEGIES FOR RESEARCH")
    print("=" * 80)

    # Print agents sorted by number
    for agent in sorted(
        agents.keys(),
        key=lambda x: int(x.replace("agent", "")) if x.replace("agent", "").isdigit() else 99,
    ):
        print(f"\n{agent.upper()} ({len(agents[agent])} strategies):")
        print("-" * 40)
        for name, desc in sorted(agents[agent]):
            desc_short = desc[:45] + "..." if len(desc) > 45 else desc
            print(f"  {name:<40} {desc_short}")

    if untagged:
        print(f"\nOTHER STRATEGIES ({len(untagged)}):")
        print("-" * 40)
        for name, desc, tags in sorted(untagged):
            tag_str = f"[{', '.join(tags[:3])}]" if tags else ""
            print(f"  {name:<40} {tag_str}")

    print("\n" + "=" * 80)
    print(f"Total: {len(all_strategies)} strategies across {len(agents)} agents")
    print("=" * 80 + "\n")


def get_strategies_for_agent(agent_tag: str) -> list[str]:
    """Get strategy names for a specific agent."""
    registry = get_default_registry()
    all_strategies = registry.get_all_strategies()

    # Normalize tag
    if not agent_tag.startswith("agent"):
        agent_tag = f"agent{agent_tag}"

    return [
        meta.name
        for meta in all_strategies
        if agent_tag in (meta.tags or [])
    ]


def run_research(
    strategy_names: list[str],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    output_dir: Path,
) -> list[StrategyResearchResult]:
    """Run research on multiple strategies."""
    db = get_database()

    config = ResearchConfig(
        train_ratio=0.60,
        purge_ratio=0.05,
        validation_ratio=0.15,
        oos_ratio=0.20,
        outer_folds=3,
        inner_folds=2,
        purge_days=7,
        wf_train_days=90,
        wf_test_days=30,
        wf_step_days=30,
        min_oos_sharpe=0.3,
        max_overfitting_score=1.5,
    )

    runner = StrategyResearchRunner(database=db, config=config)

    results: list[StrategyResearchResult] = []

    print(f"\n{'=' * 80}")
    print("STRATEGY RESEARCH PIPELINE")
    print(f"{'=' * 80}")
    print(f"\nPeriod: {start_date.date()} to {end_date.date()}")
    print(f"Strategies: {len(strategy_names)}")
    print(f"Capital: ${initial_capital:,}")
    print(f"Output: {output_dir}")

    for i, strategy_name in enumerate(strategy_names, 1):
        print(f"\n[{i}/{len(strategy_names)}] Researching: {strategy_name}")
        print("-" * 60)

        try:
            result = runner.run_strategy_research(
                strategy_name=strategy_name,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
            )

            results.append(result)

            # Print summary
            status = "PASSED" if result.passed_validation else "FAILED"
            deployable = "DEPLOYABLE" if result.is_deployable else "NOT DEPLOYABLE"

            print(f"\n  Status: {status} | {deployable}")
            print(f"  OOS Sharpe: {result.oos_sharpe:.3f}")
            print(f"  Overfitting Score: {result.overfitting_score:.3f}")
            print(f"  Confidence: {result.confidence_level.upper()}")

            if result.validation_warnings:
                print(f"  Warnings:")
                for warning in result.validation_warnings[:3]:
                    print(f"    - {warning}")

            # Export config
            config_path = export_research_config(result, output_dir / "strategy_configs")
            print(f"  Config: {config_path}")

        except Exception as e:
            print(f"\n  ERROR: {e}")
            logger.error(
                "strategy_research_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            import traceback
            traceback.print_exc()

    # Export summary
    summary_path = output_dir / "research_summary.json"
    export_research_summary(results, summary_path)

    # Print final summary
    print(f"\n{'=' * 80}")
    print("RESEARCH SUMMARY")
    print(f"{'=' * 80}")

    passed = [r for r in results if r.passed_validation]
    deployable = [r for r in results if r.is_deployable]

    print(f"\nTotal Researched: {len(results)}")
    print(f"Passed Validation: {len(passed)}")
    print(f"Deployable: {len(deployable)}")

    if deployable:
        print(f"\nDEPLOYABLE STRATEGIES (by OOS Sharpe):")
        print("-" * 60)
        for r in sorted(deployable, key=lambda x: x.oos_sharpe, reverse=True):
            print(
                f"  {r.strategy_name:<40} "
                f"Sharpe: {r.oos_sharpe:>6.3f} | "
                f"Confidence: {r.confidence_level}"
            )

    print(f"\nSummary: {summary_path}")
    print(f"{'=' * 80}\n")

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Run strategy research pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    # Strategy selection (mutually exclusive)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--strategy", "-s",
        action="append",
        dest="strategies",
        help="Specific strategy name(s) to research. Can specify multiple.",
    )
    group.add_argument(
        "--agent", "-a",
        action="append",
        dest="agents",
        help="Research all strategies for agent(s). Can specify multiple.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Research all registered strategies.",
    )
    group.add_argument(
        "--list", "-l",
        action="store_true",
        help="List all available strategies.",
    )

    # Date range
    parser.add_argument(
        "--start",
        type=str,
        default="2023-01-01",
        help="Start date (YYYY-MM-DD). Default: 2023-01-01",
    )
    parser.add_argument(
        "--end",
        type=str,
        default="2025-12-31",
        help="End date (YYYY-MM-DD). Default: 2025-12-31",
    )

    # Capital
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital. Default: 10000",
    )

    # Output
    parser.add_argument(
        "--output", "-o",
        type=str,
        default="reports/research",
        help="Output directory. Default: reports/research",
    )

    args = parser.parse_args()

    # Handle --list
    if args.list:
        list_strategies()
        return

    # Collect strategies to research
    strategy_names = []

    if args.strategies:
        strategy_names.extend(args.strategies)

    elif args.agents:
        for agent_tag in args.agents:
            strategies = get_strategies_for_agent(agent_tag)
            if not strategies:
                print(f"Warning: No strategies found for agent '{agent_tag}'")
            else:
                print(f"Found {len(strategies)} strategies for {agent_tag}")
                strategy_names.extend(strategies)

    elif args.all:
        registry = get_default_registry()
        strategy_names = [meta.name for meta in registry.get_all_strategies()]

    else:
        print("Error: Specify --strategy, --agent, --all, or --list")
        parser.print_help()
        sys.exit(1)

    if not strategy_names:
        print("No strategies to research. Use --list to see available strategies.")
        sys.exit(1)

    # Remove duplicates while preserving order
    strategy_names = list(dict.fromkeys(strategy_names))

    # Parse dates
    start_date = datetime.strptime(args.start, "%Y-%m-%d")
    end_date = datetime.strptime(args.end, "%Y-%m-%d")
    initial_capital = Decimal(str(args.capital))
    output_dir = Path(args.output)

    # Run research
    run_research(
        strategy_names=strategy_names,
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
        output_dir=output_dir,
    )


if __name__ == "__main__":
    main()
