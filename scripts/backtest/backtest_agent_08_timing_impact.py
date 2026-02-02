#!/usr/bin/env python3
"""
Agent 08 timing impact: backtest with vs without EntryTimingOptimizer.

Runs the same backtest twice (baseline vs Agent 08 timing gate) and prints
a short comparison so you can prove and tune Agent 08's impact.

Usage:
  python scripts/backtest/backtest_agent_08_timing_impact.py [--start YYYY-MM-DD] [--end YYYY-MM-DD]
"""

import sys
from pathlib import Path
from datetime import datetime
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from polytrader.backtest import BacktestEngine, BacktestConfig
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def _run_one(
    engine: BacktestEngine,
    strategies: list,
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    label: str,
) -> tuple:
    """Run backtest and return (result, label)."""
    result = engine.run_backtest(
        strategies=strategies,
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
    )
    return result, label


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Agent 08 timing impact backtest")
    parser.add_argument("--start", default="2026-01-17", help="Start date YYYY-MM-DD")
    parser.add_argument("--end", default="2026-01-19", help="End date YYYY-MM-DD")
    parser.add_argument("--capital", type=float, default=10000.0, help="Initial capital")
    args = parser.parse_args()

    start_date = datetime.fromisoformat(args.start)
    end_date = datetime.fromisoformat(args.end)
    initial_capital = Decimal(str(args.capital))

    registry = get_default_registry()
    all_names = registry.list_all()
    if not all_names:
        print("No strategies registered. Run register scripts first.")
        sys.exit(1)

    # Prefer time_decay_strategy (Agent 08) if available
    strategy_name = "time_decay_strategy" if "time_decay_strategy" in all_names else all_names[0]
    try:
        strategy = registry.create_instance(strategy_name)
    except Exception as e:
        print(f"Failed to create strategy {strategy_name}: {e}")
        sys.exit(1)

    strategies = [strategy]
    print(f"Strategy: {strategy_name}")
    print(f"Period: {start_date.date()} to {end_date.date()}, capital={initial_capital}")
    print()

    # Baseline: no timing optimizer
    config_baseline = BacktestConfig(use_entry_timing_optimizer=False)
    engine_baseline = BacktestEngine(config=config_baseline)
    result_baseline, _ = _run_one(
        engine_baseline, strategies, start_date, end_date, initial_capital, "baseline"
    )

    # Agent 08: timing optimizer on
    config_agent08 = BacktestConfig(use_entry_timing_optimizer=True)
    engine_agent08 = BacktestEngine(config=config_agent08)
    result_agent08, _ = _run_one(
        engine_agent08, strategies, start_date, end_date, initial_capital, "agent08"
    )

    # Comparison
    def pct(x: float) -> str:
        return f"{x:.2f}%"
    def num(n: int) -> str:
        return str(n)

    print("=" * 60)
    print("AGENT 08 TIMING IMPACT")
    print("=" * 60)
    print(f"{'Metric':<24} {'Baseline':<14} {'Agent 08':<14} {'Delta':<14}")
    print("-" * 60)
    print(f"{'Total return':<24} {pct(result_baseline.total_return_pct):<14} {pct(result_agent08.total_return_pct):<14} {pct(result_agent08.total_return_pct - result_baseline.total_return_pct):<14}")
    print(f"{'Sharpe ratio':<24} {result_baseline.sharpe_ratio:<14.2f} {result_agent08.sharpe_ratio:<14.2f} {result_agent08.sharpe_ratio - result_baseline.sharpe_ratio:+.2f}")
    print(f"{'Win rate':<24} {result_baseline.win_rate:<14.2%} {result_agent08.win_rate:<14.2%} {(result_agent08.win_rate - result_baseline.win_rate):+.2%}")
    print(f"{'Total trades':<24} {num(result_baseline.total_trades):<14} {num(result_agent08.total_trades):<14} {result_agent08.total_trades - result_baseline.total_trades:+d}")
    if hasattr(result_baseline, "max_drawdown_pct") and result_baseline.max_drawdown_pct is not None:
        print(f"{'Max drawdown':<24} {pct(result_baseline.max_drawdown_pct):<14} {pct(getattr(result_agent08, 'max_drawdown_pct', 0) or 0):<14} {pct((getattr(result_agent08, 'max_drawdown_pct', 0) or 0) - (result_baseline.max_drawdown_pct or 0)):<14}")
    print("=" * 60)
    print("\nUse this delta to document Agent 08 impact (see PROMPTS/AGENTS/AGENT_08_NEXT_STEPS_TO_WIN.md).")


if __name__ == "__main__":
    main()
