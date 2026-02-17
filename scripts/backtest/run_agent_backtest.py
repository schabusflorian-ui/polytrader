#!/usr/bin/env python3
"""
Run backtest for individual agents or specific strategies.

Usage:
    # Backtest a specific agent
    python scripts/backtest/run_agent_backtest.py --agent agent08

    # Backtest multiple agents
    python scripts/backtest/run_agent_backtest.py --agent agent05 --agent agent08

    # Backtest specific strategies by name
    python scripts/backtest/run_agent_backtest.py --strategy trend_following --strategy mean_reversion

    # List available agents and strategies
    python scripts/backtest/run_agent_backtest.py --list

    # Custom date range and capital
    python scripts/backtest/run_agent_backtest.py --agent agent08 \
        --start 2024-10-01 --end 2024-12-31 --capital 10000
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import argparse
import os
from datetime import datetime
from decimal import Decimal
import json
from collections import defaultdict

from polytrader.core.logging import setup_logging, get_logger
from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.backtest.data_provider import DataProvider
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


def get_strategies_by_tags(registry, tags: list[str]) -> dict[str, list[str]]:
    """Get strategies grouped by tag."""
    all_strategies = registry.get_all_strategies()
    result = defaultdict(list)

    for meta in all_strategies:
        strategy_tags = meta.tags or []
        for tag in tags:
            if tag in strategy_tags:
                result[tag].append(meta.name)

    return dict(result)


def list_agents_and_strategies(registry):
    """List all available agents and their strategies."""
    all_strategies = registry.get_all_strategies()

    # Group by agent tag
    agents = defaultdict(list)
    untagged = []

    for meta in all_strategies:
        tags = meta.tags or []
        agent_tags = [t for t in tags if t.startswith('agent')]

        if agent_tags:
            for tag in agent_tags:
                agents[tag].append((meta.name, meta.description or ''))
        else:
            untagged.append((meta.name, meta.description or '', tags))

    print("\n" + "=" * 80)
    print("AVAILABLE AGENTS AND STRATEGIES")
    print("=" * 80)

    # Print agents sorted by number
    for agent in sorted(agents.keys(), key=lambda x: int(x.replace('agent', '')) if x.replace('agent', '').isdigit() else 99):
        print(f"\n{agent.upper()} ({len(agents[agent])} strategies):")
        print("-" * 40)
        for name, desc in sorted(agents[agent]):
            desc_short = desc[:50] + "..." if len(desc) > 50 else desc
            print(f"  {name:<35} {desc_short}")

    if untagged:
        print(f"\nOTHER STRATEGIES ({len(untagged)}):")
        print("-" * 40)
        for name, desc, tags in sorted(untagged):
            tag_str = f"[{', '.join(tags[:3])}]" if tags else ""
            print(f"  {name:<35} {tag_str}")

    print("\n" + "=" * 80)
    print(f"Total: {len(all_strategies)} strategies across {len(agents)} agents")
    print("=" * 80 + "\n")


def run_backtest(
    strategies: list,
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    label: str = "custom",
):
    """Run backtest for given strategies."""
    db = get_database()

    # Configure backtest
    # NOTE: enable_factors=False because we're backtesting historical data
    # and don't have pre-computed factor scores for all historical dates.
    config = BacktestConfig(
        timeframe=Timeframe.HOUR_1,
        timestep_minutes=60,
        slippage_bps=20,
        fee_rate=Decimal("0.025"),
        gas_fee_per_trade=Decimal("0.05"),
        enable_slippage=True,
        enable_fees=True,
        enable_gas_fees=True,
        enable_market_impact_feedback=True,
        min_liquidity=Decimal("100"),
        min_price_levels=3,
        enable_factors=False,  # Disabled for historical backtesting
        enable_intelligence=False,  # Disabled for historical backtesting
        enable_indicators=False,  # Disabled for speed
    )

    engine = BacktestEngine(database=db, config=config)

    print(f"\nRunning backtest...")
    print(f"  Period: {start_date.date()} to {end_date.date()}")
    print(f"  Strategies: {len(strategies)}")
    print(f"  Capital: ${initial_capital:,}")

    try:
        result = engine.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )
    except Exception as e:
        print(f"\nBacktest failed: {e}")
        import traceback
        traceback.print_exc()
        return None

    # Print results
    print("\n" + "=" * 80)
    print(f"BACKTEST RESULTS - {label.upper()}")
    print("=" * 80)

    print(f"\nPerformance:")
    print(f"  Total Return:  {result.total_return_pct:>8.2f}%")
    print(f"  Sharpe Ratio:  {result.sharpe_ratio:>8.2f}")
    print(f"  Max Drawdown:  {result.max_drawdown_pct:>8.2f}%")
    print(f"  Win Rate:      {result.win_rate*100:>8.1f}%")
    print(f"  Total Trades:  {result.total_trades:>8,}")
    if result.total_trades > 0:
        print(f"  Profit Factor: {result.profit_factor:>8.2f}")

    # Strategy attribution
    strategy_pnl = defaultdict(lambda: {'trades': 0, 'pnl': Decimal(0), 'wins': 0})
    for trade in result.trades:
        name = getattr(trade, 'strategy_name', 'unknown')
        strategy_pnl[name]['trades'] += 1
        strategy_pnl[name]['pnl'] += Decimal(str(trade.pnl))
        if trade.pnl > 0:
            strategy_pnl[name]['wins'] += 1

    if strategy_pnl:
        print(f"\nStrategy Attribution:")
        print(f"  {'Strategy':<40} {'Trades':>7} {'Win%':>6} {'PnL':>12}")
        print("  " + "-" * 70)

        for name, stats in sorted(strategy_pnl.items(), key=lambda x: x[1]['pnl'], reverse=True):
            win_rate = (stats['wins'] / stats['trades'] * 100) if stats['trades'] > 0 else 0
            print(f"  {name:<40} {stats['trades']:>7,} {win_rate:>5.1f}% ${stats['pnl']:>11,.2f}")

    print("\n" + "=" * 80 + "\n")

    # Save results
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"reports/backtest_{label}_{timestamp}.json"

    output_data = {
        "label": label,
        "config": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "initial_capital": str(initial_capital),
            "strategies": [s.name for s in strategies],
        },
        "performance": {
            "total_return_pct": result.total_return_pct,
            "sharpe_ratio": result.sharpe_ratio,
            "max_drawdown_pct": result.max_drawdown_pct,
            "win_rate": result.win_rate,
            "total_trades": result.total_trades,
            "profit_factor": result.profit_factor if result.total_trades > 0 else 0.0,
        },
        "strategy_attribution": {
            name: {
                "trades": stats['trades'],
                "pnl": float(stats['pnl']),
                "win_rate": (stats['wins'] / stats['trades']) if stats['trades'] > 0 else 0,
            }
            for name, stats in strategy_pnl.items()
        },
    }

    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"Results saved to: {output_file}")

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Run backtest for individual agents or strategies",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    parser.add_argument(
        "--agent", "-a",
        action="append",
        dest="agents",
        help="Agent tag to backtest (e.g., agent05, agent08). Can specify multiple.",
    )
    parser.add_argument(
        "--strategy", "-s",
        action="append",
        dest="strategies",
        help="Specific strategy name to backtest. Can specify multiple.",
    )
    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="List all available agents and strategies",
    )
    parser.add_argument(
        "--start",
        type=str,
        default="2024-10-01",
        help="Start date (YYYY-MM-DD). Default: 2024-10-01",
    )
    parser.add_argument(
        "--end",
        type=str,
        default="2024-12-31",
        help="End date (YYYY-MM-DD). Default: 2024-12-31",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital. Default: 10000",
    )

    args = parser.parse_args()

    # Environment variable overrides (for Railway)
    # BACKTEST_AGENTS: comma-separated agents (e.g., "agent03,agent08")
    # BACKTEST_STRATEGIES: comma-separated strategies
    # BACKTEST_START, BACKTEST_END: date strings
    # BACKTEST_CAPITAL: initial capital
    if os.environ.get('BACKTEST_AGENTS'):
        args.agents = [a.strip() for a in os.environ['BACKTEST_AGENTS'].split(',')]
    if os.environ.get('BACKTEST_STRATEGIES'):
        args.strategies = [s.strip() for s in os.environ['BACKTEST_STRATEGIES'].split(',')]
    if os.environ.get('BACKTEST_START'):
        args.start = os.environ['BACKTEST_START']
    if os.environ.get('BACKTEST_END'):
        args.end = os.environ['BACKTEST_END']
    if os.environ.get('BACKTEST_CAPITAL'):
        args.capital = float(os.environ['BACKTEST_CAPITAL'])

    # Load registry
    registry = get_default_registry()

    if args.list:
        list_agents_and_strategies(registry)
        return

    if not args.agents and not args.strategies:
        print("Error: Specify --agent or --strategy, or use --list to see options")
        parser.print_help()
        sys.exit(1)

    # Collect strategies
    strategies_to_run = []
    label_parts = []

    if args.agents:
        for agent_tag in args.agents:
            # Normalize tag
            if not agent_tag.startswith('agent'):
                agent_tag = f"agent{agent_tag}"

            all_strategies = registry.get_all_strategies()
            matching = [
                meta.name for meta in all_strategies
                if agent_tag in (meta.tags or [])
            ]

            if not matching:
                print(f"Warning: No strategies found for tag '{agent_tag}'")
                continue

            print(f"\n{agent_tag.upper()}: Found {len(matching)} strategies")
            for name in matching:
                print(f"  - {name}")
                try:
                    strategy = registry.create_instance(name)
                    strategies_to_run.append(strategy)
                except Exception as e:
                    print(f"    (failed to load: {e})")

            label_parts.append(agent_tag)

    if args.strategies:
        for name in args.strategies:
            try:
                strategy = registry.create_instance(name)
                strategies_to_run.append(strategy)
                label_parts.append(name)
            except Exception as e:
                print(f"Error loading strategy '{name}': {e}")

    if not strategies_to_run:
        print("\nNo valid strategies to run. Exiting.")
        sys.exit(1)

    # Parse dates
    start_date = datetime.strptime(args.start, "%Y-%m-%d")
    end_date = datetime.strptime(args.end, "%Y-%m-%d")
    initial_capital = Decimal(str(args.capital))

    # Create label
    label = "_".join(label_parts[:3])  # Limit label length

    # Run backtest
    run_backtest(
        strategies=strategies_to_run,
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
        label=label,
    )


if __name__ == "__main__":
    main()
