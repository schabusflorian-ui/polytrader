#!/usr/bin/env python3
"""
Backtest CLI Entry Point.

Command-line interface for running backtests, listing strategies, and viewing results.

Usage:
    # List all available strategies
    python scripts/backtest/backtest_cli.py list-strategies
    
    # Run a backtest
    python scripts/backtest/backtest_cli.py run --strategy mean_reversion --start 2026-01-01 --end 2026-01-15 --capital 10000
    
    # View a backtest result
    python scripts/backtest/backtest_cli.py view --result-id <uuid>
    
    # Compare multiple results
    python scripts/backtest/backtest_cli.py compare --result-ids <uuid1> <uuid2>
    
    # Run walk-forward validation
    python scripts/backtest/backtest_cli.py walk-forward --strategy mean_reversion --start 2026-01-01 --end 2026-01-29
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.backtest.cli import BacktestCLI
from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def list_strategies(args):
    """List all available strategies."""
    cli = BacktestCLI()
    strategies = cli.get_all_strategies()
    
    print("\n" + "=" * 80)
    print("AVAILABLE STRATEGIES FOR BACKTESTING")
    print("=" * 80)
    print(f"\nTotal: {len(strategies)} strategies registered\n")
    
    # Group by tags
    by_agent = {}
    other = []
    
    for s in strategies:
        tags = s.get("tags", [])
        agent_tag = next((t for t in tags if t.startswith("agent")), None)
        if agent_tag:
            if agent_tag not in by_agent:
                by_agent[agent_tag] = []
            by_agent[agent_tag].append(s)
        else:
            other.append(s)
    
    # Print by agent
    for agent_tag in sorted(by_agent.keys()):
        print(f"\n[{agent_tag.upper()}]")
        print("-" * 40)
        for s in by_agent[agent_tag]:
            name = s["name"]
            version = s.get("version", "1.0.0")
            desc = (s.get("description") or "")[:50]
            print(f"  {name:<35} v{version}")
            if desc:
                print(f"    {desc}...")
    
    if other:
        print("\n[OTHER STRATEGIES]")
        print("-" * 40)
        for s in other:
            name = s["name"]
            version = s.get("version", "1.0.0")
            desc = (s.get("description") or "")[:50]
            print(f"  {name:<35} v{version}")
            if desc:
                print(f"    {desc}...")
    
    print("\n" + "=" * 80)
    print("\nUsage: python scripts/backtest/backtest_cli.py run --strategy <name> --start YYYY-MM-DD --end YYYY-MM-DD")
    print("=" * 80 + "\n")


def run_backtest(args):
    """Run a backtest."""
    cli = BacktestCLI()
    
    # Parse dates
    try:
        start_date = datetime.fromisoformat(args.start)
        end_date = datetime.fromisoformat(args.end)
    except ValueError as e:
        print(f"Error: Invalid date format. Use YYYY-MM-DD. {e}")
        sys.exit(1)
    
    # Run backtest
    try:
        result_id = cli.run_backtest(
            strategy_name=args.strategy,
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal(str(args.capital)),
            config_path=args.config,
        )
        print(f"\nBacktest completed. Result ID: {result_id}")
    except Exception as e:
        print(f"\nError running backtest: {e}")
        logger.exception("backtest_failed")
        sys.exit(1)


def view_result(args):
    """View a backtest result."""
    cli = BacktestCLI()
    
    try:
        result = cli.view_result(args.result_id)
        
        print("\n" + "=" * 80)
        print("BACKTEST RESULT")
        print("=" * 80)
        print(f"\nResult ID: {result.get('result_id')}")
        print(f"Strategy: {result.get('strategy_name')}")
        print(f"Period: {result.get('start_date')} to {result.get('end_date')}")
        print("\nPerformance Metrics:")
        print("-" * 40)
        print(f"  Total Return: {result.get('total_return_pct', 0):.2f}%")
        print(f"  Sharpe Ratio: {result.get('sharpe_ratio', 0):.2f}")
        print(f"  Max Drawdown: {result.get('max_drawdown_pct', 0):.2f}%")
        print(f"  Win Rate: {result.get('win_rate', 0):.1f}%")
        print(f"  Total Trades: {result.get('total_trades', 0)}")
        print("\n" + "=" * 80 + "\n")
    except FileNotFoundError:
        print(f"\nError: Result '{args.result_id}' not found.")
        sys.exit(1)


def run_walk_forward(args):
    """Run walk-forward validation."""
    from datetime import timedelta
    
    registry = get_default_registry()
    
    # Parse dates
    try:
        start_date = datetime.fromisoformat(args.start)
        end_date = datetime.fromisoformat(args.end)
    except ValueError as e:
        print(f"Error: Invalid date format. Use YYYY-MM-DD. {e}")
        sys.exit(1)
    
    # Get strategy
    try:
        strategy = registry.create_instance(args.strategy)
    except Exception as e:
        print(f"Error: Strategy '{args.strategy}' not found: {e}")
        sys.exit(1)
    
    # Run walk-forward
    print(f"\nRunning walk-forward validation for '{args.strategy}'...")
    print(f"Period: {start_date.date()} to {end_date.date()}")
    print(f"Train: {args.train_days} days, Test: {args.test_days} days")
    
    config = BacktestConfig()
    analyzer = WalkForwardAnalyzer(config=config)
    
    try:
        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            train_period=timedelta(days=args.train_days),
            test_period=timedelta(days=args.test_days),
            initial_capital=Decimal(str(args.capital)),
        )
        
        # Print report
        report = analyzer.generate_walk_forward_report(result)
        print(report)
        
        # Overfitting analysis
        analysis = analyzer.analyze_overfitting(result)
        print("\nOVERFITTING ANALYSIS")
        print("-" * 40)
        print(f"  Overfitting Detected: {analysis['overfitting_detected']}")
        print(f"  Overfitting Score: {analysis['overfitting_score']:.2f}")
        print(f"  Severity: {analysis['severity']}")
        print(f"  Consistency Score: {analysis['consistency_score']:.2%}")
        
    except Exception as e:
        print(f"\nError running walk-forward: {e}")
        logger.exception("walk_forward_failed")
        sys.exit(1)


def compare_results(args):
    """Compare multiple backtest results."""
    cli = BacktestCLI()
    
    try:
        comparison = cli.compare_results(args.result_ids)
        
        print("\n" + "=" * 80)
        print("STRATEGY COMPARISON")
        print("=" * 80)
        
        # Print comparison table
        print(f"\n{'Metric':<25} " + " ".join(f"{rid[:8]:<15}" for rid in args.result_ids))
        print("-" * (25 + 15 * len(args.result_ids)))
        
        # This would need the actual comparison implementation
        print("\n(Comparison details would be shown here)")
        
    except FileNotFoundError as e:
        print(f"\nError: {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Backtest CLI for Polytrader",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # List strategies command
    list_parser = subparsers.add_parser("list-strategies", help="List all available strategies")
    list_parser.set_defaults(func=list_strategies)
    
    # Run backtest command
    run_parser = subparsers.add_parser("run", help="Run a backtest")
    run_parser.add_argument("--strategy", "-s", required=True, help="Strategy name")
    run_parser.add_argument("--start", required=True, help="Start date (YYYY-MM-DD)")
    run_parser.add_argument("--end", required=True, help="End date (YYYY-MM-DD)")
    run_parser.add_argument("--capital", "-c", type=float, default=10000, help="Initial capital (default: 10000)")
    run_parser.add_argument("--config", help="Path to config file (YAML/JSON)")
    run_parser.set_defaults(func=run_backtest)
    
    # View result command
    view_parser = subparsers.add_parser("view", help="View a backtest result")
    view_parser.add_argument("--result-id", "-r", required=True, help="Result ID (UUID)")
    view_parser.set_defaults(func=view_result)
    
    # Walk-forward command
    wf_parser = subparsers.add_parser("walk-forward", help="Run walk-forward validation")
    wf_parser.add_argument("--strategy", "-s", required=True, help="Strategy name")
    wf_parser.add_argument("--start", required=True, help="Start date (YYYY-MM-DD)")
    wf_parser.add_argument("--end", required=True, help="End date (YYYY-MM-DD)")
    wf_parser.add_argument("--train-days", type=int, default=7, help="Training period in days (default: 7)")
    wf_parser.add_argument("--test-days", type=int, default=3, help="Test period in days (default: 3)")
    wf_parser.add_argument("--capital", "-c", type=float, default=10000, help="Initial capital (default: 10000)")
    wf_parser.set_defaults(func=run_walk_forward)
    
    # Compare results command
    compare_parser = subparsers.add_parser("compare", help="Compare multiple backtest results")
    compare_parser.add_argument("--result-ids", "-r", nargs="+", required=True, help="Result IDs to compare")
    compare_parser.set_defaults(func=compare_results)
    
    args = parser.parse_args()
    
    if args.command is None:
        parser.print_help()
        sys.exit(0)
    
    args.func(args)


if __name__ == "__main__":
    main()
