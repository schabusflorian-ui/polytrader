#!/usr/bin/env python3
"""
Run OOS validation backtests for promoted strategies.

Runs each strategy with its current registry defaults on out-of-sample data
(60 days ending 2025-03-01, 200 markets) to validate performance before
deploying to paper trading.

Results are printed to stdout (for Railway log capture) and saved to
reports/optimization/<strategy_name>.json.
"""

import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os as _os
_os.environ.setdefault("ENVIRONMENT", "production")

from polytrader.backtest.engine import BacktestConfig
from polytrader.backtest.strategy_optimization_pipeline import StrategyOptimizationPipeline
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# --- Configuration ---
STRATEGIES = [
    "mean_reversion_value_strategy",
    "systematic_risk_parity",
    "whale_following_enhanced",
]
DAYS = 30
END_DATE = datetime(2026, 3, 1)
CAPITAL = Decimal("10000")
MAX_MARKETS = 200


def main():
    from datetime import timedelta

    start_date = END_DATE - timedelta(days=DAYS)

    print("=" * 80)
    print("OOS VALIDATION BACKTESTS")
    print("=" * 80)
    print(f"  Period:     {start_date.date()} to {END_DATE.date()} ({DAYS} days)")
    print(f"  Markets:    up to {MAX_MARKETS}")
    print(f"  Capital:    ${CAPITAL}")
    print(f"  Strategies: {', '.join(STRATEGIES)}")
    print()

    config = BacktestConfig(
        min_confidence=0.05,
        enable_factors=False,
        enable_intelligence=False,
        enable_indicators=False,
    )

    pipeline = StrategyOptimizationPipeline(
        config=config,
        max_markets=MAX_MARKETS,
    )

    results = {}

    for strategy_name in STRATEGIES:
        print(f"\n{'=' * 70}")
        print(f"BASELINE: {strategy_name}")
        print(f"{'=' * 70}")
        print(f"  Period: {start_date.date()} to {END_DATE.date()}")
        print(f"  Max markets: {MAX_MARKETS}")

        try:
            result = pipeline.measure_baseline(
                strategy_name=strategy_name,
                start_date=start_date,
                end_date=END_DATE,
                initial_capital=CAPITAL,
            )

            print(f"  Sharpe:        {result.sharpe_ratio:.3f}")
            print(f"  Sortino:       {result.sortino_ratio:.3f}")
            print(f"  Return:        {result.total_return_pct:.2f}%")
            print(f"  Max DD:        {result.max_drawdown_pct:.2f}%")
            print(f"  Win Rate:      {result.win_rate:.2f}")
            print(f"  Profit Factor: {result.profit_factor:.2f}")
            print(f"  Trades:        {result.total_trades}")

            # Per-category breakdown
            if result.category_performance:
                print(f"\n  Per-Category Performance:")
                print(f"  {'Category':<25} {'Trades':>7} {'Win%':>6} {'PnL':>10} {'PF':>6}")
                print(f"  {'-' * 60}")
                for cat, cp in sorted(
                    result.category_performance.items(),
                    key=lambda x: float(x[1].total_pnl),
                    reverse=True,
                ):
                    print(
                        f"  {cat:<25} {cp.total_trades:>7d} "
                        f"{cp.win_rate * 100:>5.1f}% "
                        f"${float(cp.total_pnl):>9.2f} "
                        f"{cp.profit_factor:>5.2f}"
                    )

            # Generate and save report
            report = pipeline.generate_report(strategy_name, baseline=result)
            report_path = f"reports/optimization/{strategy_name}.json"
            print(f"\n  Report saved: {report_path}")

            # Also dump report JSON to stdout for Railway log capture
            report_file = Path(report_path)
            if report_file.exists():
                report_data = json.loads(report_file.read_text())
                print(f"\n  === JSON REPORT START: {strategy_name} ===")
                print(json.dumps(report_data, indent=2, default=str))
                print(f"  === JSON REPORT END: {strategy_name} ===")

            results[strategy_name] = {
                "sharpe": result.sharpe_ratio,
                "sortino": result.sortino_ratio,
                "return_pct": result.total_return_pct,
                "max_dd_pct": result.max_drawdown_pct,
                "win_rate": result.win_rate,
                "profit_factor": result.profit_factor,
                "trades": result.total_trades,
            }

        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
            results[strategy_name] = {"error": str(e)}

    # Summary comparison
    print(f"\n{'=' * 80}")
    print("VALIDATION SUMMARY")
    print(f"{'=' * 80}")
    print(f"\n  {'Strategy':<35} {'Sharpe':>7} {'Return':>8} {'MaxDD':>7} {'Win%':>6} {'Trades':>7}")
    print(f"  {'-' * 75}")

    for name, r in results.items():
        if "error" in r:
            print(f"  {name:<35} ERROR: {r['error'][:40]}")
        else:
            print(
                f"  {name:<35} {r['sharpe']:>7.3f} {r['return_pct']:>7.2f}% "
                f"{r['max_dd_pct']:>6.2f}% {r['win_rate'] * 100:>5.1f}% {r['trades']:>7d}"
            )

    print(f"\n{'=' * 80}")
    print("Validation complete.")


if __name__ == "__main__":
    main()
