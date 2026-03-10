#!/usr/bin/env python3
"""
Slippage Sensitivity Analysis.

Tests strategy robustness by running backtests at multiple slippage levels.
Strategies that die at realistic slippage (50-100bps) are fragile —
their backtest alpha likely doesn't survive real execution costs.

Usage:
    # Test all deployed agents' primary strategies
    python scripts/backtest/analyze_slippage_sensitivity.py

    # Test specific strategies
    python scripts/backtest/analyze_slippage_sensitivity.py \
        --strategy time_decay_strategy --strategy insider_signal_strategy

    # Custom slippage levels
    python scripts/backtest/analyze_slippage_sensitivity.py \
        --slippage 10 20 50 100 200 300

    # Custom date range
    python scripts/backtest/analyze_slippage_sensitivity.py \
        --start 2024-06-01 --end 2024-12-31
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os as _os
_os.environ["ENVIRONMENT"] = "production"

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)

# Default slippage levels to test (basis points)
DEFAULT_SLIPPAGE_LEVELS = [20, 50, 100, 200]

# Primary strategies for each deployed agent (one per agent to keep runtime sane)
DEFAULT_STRATEGIES = [
    # Agent 01 - Core strategies
    "time_decay_strategy",
    # Agent 02 - Sentiment
    "sentiment_mean_reversion_enhanced",
    # Agent 03 - Arbitrage
    "statistical_arbitrage",
    # Agent 04 - Orderflow
    "predictive_orderflow",
    # Agent 05 - Tail risk
    "tail_risk_taleb_style",
    # Agent 07 - Whale
    "whale_following_enhanced",
    # Agent 08 - Time decay value
    "time_decay_value_strategy",
    # Agent 09 - Momentum value
    "momentum_value_strategy",
    # Maker strategies (expected to be fragile)
    "spread_capture_strategy",
    "liquidity_farming_strategy",
]


def make_config(slippage_bps: int) -> BacktestConfig:
    """Create backtest config for a specific slippage level."""
    return BacktestConfig(
        timeframe=Timeframe.HOUR_1,
        timestep_minutes=60,
        slippage_bps=slippage_bps,
        enable_slippage=True,
        enable_fees=True,
        enable_gas_fees=True,
        enable_market_impact_feedback=True,
        min_liquidity=Decimal("100"),
        min_price_levels=3,
        enable_factors=False,
        enable_intelligence=False,
        enable_indicators=False,
        enable_orderbook_prefetch=False,  # Skip 8834 orderbook queries; proxy derives from OHLCV
        max_ohlcv_bars=100,  # Truncate bars per strategy call (most use <50 bar lookback)
        force_market_orders=True,  # Force MARKET type so slippage_bps is not neutralised by LIMIT clamp
    )


def run_sweep(
    strategy_names: list[str],
    slippage_levels: list[int],
    start_date: datetime,
    end_date: datetime,
    initial_capital: Decimal,
    checkpoint_path: str | None = None,
) -> dict:
    """Run backtests for each strategy at each slippage level.

    Saves incremental checkpoint after each strategy so partial results
    are preserved if the run crashes mid-sweep.

    Returns:
        {strategy_name: {slippage_bps: metrics_dict}}
    """
    db = get_database()
    registry = get_default_registry()
    results = {}

    total_strategies = len(strategy_names)
    total_runs = total_strategies * len(slippage_levels)
    run_count = 0

    for strat_idx, strategy_name in enumerate(strategy_names, 1):
        # Resolve strategy
        try:
            strategy = registry.create_instance(strategy_name)
        except Exception as e:
            print(f"  SKIP {strategy_name}: {e}")
            continue

        results[strategy_name] = {}

        for slippage_bps in slippage_levels:
            run_count += 1
            label = f"[{run_count}/{total_runs}]"
            print(f"  {label} {strategy_name} @ {slippage_bps}bps ... ", end="", flush=True)

            # Fresh engine + strategy per slippage level to avoid shared-state issues.
            # force_market_orders=True in config ensures LIMIT order clamp doesn't
            # neutralise the slippage_bps variation (LIMIT fills are clamped to limit price).
            fresh_strategy = registry.create_instance(strategy_name)
            config = make_config(slippage_bps)
            engine = BacktestEngine(database=db, config=config)
            # Disable orderbook-depth-based slippage: the proxy has 1 level,
            # so the depth walk always returns slippage=0 regardless of bps.
            engine.simulator.slippage_model.use_orderbook_depth = False

            try:
                result = engine.run_backtest(
                    strategies=[fresh_strategy],
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                    max_markets=200,  # Sample 200 markets for speed; full universe ~4400
                )

                metrics = {
                    "total_return_pct": round(result.total_return_pct, 3),
                    "sharpe_ratio": round(result.sharpe_ratio, 3),
                    "sortino_ratio": round(result.sortino_ratio, 3),
                    "max_drawdown_pct": round(result.max_drawdown_pct, 3),
                    "win_rate": round(result.win_rate, 4),
                    "total_trades": result.total_trades,
                    "profit_factor": round(result.profit_factor, 3),
                    "total_pnl": float(result.total_pnl),
                    "total_fees": float(result.total_fees),
                    "avg_clv": round(result.avg_clv, 4),
                    "calmar_ratio": round(result.calmar_ratio, 3),
                    "fidelity_warnings": result.validation_warnings,
                }

                results[strategy_name][slippage_bps] = metrics
                print(
                    f"Sharpe={metrics['sharpe_ratio']:+.2f}  "
                    f"Return={metrics['total_return_pct']:+.1f}%  "
                    f"Trades={metrics['total_trades']}"
                )

            except Exception as e:
                print(f"FAILED: {e}")
                results[strategy_name][slippage_bps] = {"error": str(e)}

        # --- Checkpoint after each strategy ---
        if checkpoint_path:
            try:
                Path(checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
                checkpoint_data = {
                    "analysis": "slippage_sensitivity",
                    "checkpoint": True,
                    "strategies_completed": strat_idx,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "results": results,
                }
                with open(checkpoint_path, "w") as _f:
                    json.dump(checkpoint_data, _f, indent=2, default=str)
                print(f"  [checkpoint saved: {strat_idx}/{len(strategy_names)} strategies]")
            except Exception as _e:
                print(f"  [checkpoint FAILED: {_e}]")

    return results


def print_summary_table(results: dict, slippage_levels: list[int]) -> None:
    """Print comparison table to stdout."""
    print("\n" + "=" * 100)
    print("SLIPPAGE SENSITIVITY ANALYSIS")
    print("=" * 100)

    # --- Sharpe Ratio Table ---
    print(f"\n{'SHARPE RATIO':^100}")
    header = f"  {'Strategy':<38}"
    for bps in slippage_levels:
        header += f" {bps:>5}bps"
    header += "   Fragile?"
    print(header)
    print("  " + "-" * 96)

    for strategy_name, slippage_results in sorted(results.items()):
        row = f"  {strategy_name:<38}"
        sharpes = []
        for bps in slippage_levels:
            m = slippage_results.get(bps, {})
            if "error" in m:
                row += "    ERR"
                sharpes.append(None)
            else:
                s = m.get("sharpe_ratio", 0)
                sharpes.append(s)
                row += f" {s:>7.2f}"

        # Flag as fragile if Sharpe goes negative at 100bps
        fragile = ""
        valid = [s for s in sharpes if s is not None]
        if len(valid) >= 2:
            baseline = valid[0]
            at_100 = None
            for i, bps in enumerate(slippage_levels):
                if bps >= 100 and i < len(sharpes) and sharpes[i] is not None:
                    at_100 = sharpes[i]
                    break
            if at_100 is not None and at_100 <= 0 and baseline > 0:
                fragile = "  << FRAGILE"
            elif at_100 is not None and baseline > 0 and at_100 < baseline * 0.3:
                fragile = "  << WEAK"

        # Check fidelity warnings
        any_warnings = any(
            m.get("fidelity_warnings", [])
            for m in slippage_results.values()
            if isinstance(m, dict) and "fidelity_warnings" in m
        )
        if any_warnings:
            fragile += " [LOW FIDELITY]"

        row += f"   {fragile}"
        print(row)

    # --- Return Table ---
    print(f"\n{'TOTAL RETURN %':^100}")
    header = f"  {'Strategy':<38}"
    for bps in slippage_levels:
        header += f" {bps:>5}bps"
    print(header)
    print("  " + "-" * 96)

    for strategy_name, slippage_results in sorted(results.items()):
        row = f"  {strategy_name:<38}"
        for bps in slippage_levels:
            m = slippage_results.get(bps, {})
            if "error" in m:
                row += "    ERR"
            else:
                r = m.get("total_return_pct", 0)
                row += f" {r:>+7.1f}"
        print(row)

    # --- Trade Count Table ---
    print(f"\n{'TRADE COUNT':^100}")
    header = f"  {'Strategy':<38}"
    for bps in slippage_levels:
        header += f" {bps:>5}bps"
    print(header)
    print("  " + "-" * 96)

    for strategy_name, slippage_results in sorted(results.items()):
        row = f"  {strategy_name:<38}"
        for bps in slippage_levels:
            m = slippage_results.get(bps, {})
            if "error" in m:
                row += "    ERR"
            else:
                t = m.get("total_trades", 0)
                row += f" {t:>7,}"
        print(row)

    # --- Interpretation ---
    print("\n" + "-" * 100)
    print("Interpretation:")
    print("  FRAGILE:       Sharpe goes negative at 100bps — alpha doesn't survive realistic execution")
    print("  WEAK:          Sharpe drops >70% at 100bps — strategy is slippage-sensitive")
    print("  LOW FIDELITY:  Strategy edge lifetime < bar resolution — backtest results unreliable")
    print("  Stable Sharpe across levels = robust alpha from information advantage")
    print("  Sharpe collapses with slippage = edge comes from execution timing, not information")
    print("=" * 100 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Slippage sensitivity analysis")
    parser.add_argument(
        "--strategy", action="append", default=None,
        help="Strategy name (repeat for multiple). Defaults to all primary agent strategies.",
    )
    parser.add_argument(
        "--slippage", nargs="+", type=int, default=None,
        help=f"Slippage levels in bps (default: {DEFAULT_SLIPPAGE_LEVELS})",
    )
    parser.add_argument("--start", type=str, default="2024-10-01", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, default="2025-03-01", help="End date (YYYY-MM-DD)")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital (default: 10000)")
    parser.add_argument("--output", type=str, default=None, help="Output JSON path")
    args = parser.parse_args()

    strategy_names = args.strategy or DEFAULT_STRATEGIES
    slippage_levels = args.slippage or DEFAULT_SLIPPAGE_LEVELS
    start_date = datetime.strptime(args.start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end_date = datetime.strptime(args.end, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    initial_capital = Decimal(str(args.capital))

    print("\n" + "=" * 80)
    print("SLIPPAGE SENSITIVITY ANALYSIS")
    print("=" * 80)
    print(f"  Period:     {start_date.date()} to {end_date.date()}")
    print(f"  Capital:    ${initial_capital:,.0f}")
    print(f"  Strategies: {len(strategy_names)}")
    print(f"  Slippage:   {slippage_levels} bps")
    print(f"  Total runs: {len(strategy_names) * len(slippage_levels)}")
    print("=" * 80 + "\n")

    # Determine output path upfront so checkpoint and final file share the same path.
    output_path = args.output or f"reports/analysis/slippage_sensitivity_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    print(f"  Output:     {output_path}\n")

    results = run_sweep(
        strategy_names=strategy_names,
        slippage_levels=slippage_levels,
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
        checkpoint_path=output_path,
    )

    print_summary_table(results, slippage_levels)

    # Save final results (overwrite checkpoint with completed=True marker)

    output_data = {
        "analysis": "slippage_sensitivity",
        "checkpoint": False,  # Final complete result
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "initial_capital": float(initial_capital),
            "slippage_levels_bps": slippage_levels,
            "strategies": strategy_names,
        },
        "results": results,
    }

    with open(output_path, "w") as f:
        json.dump(output_data, f, indent=2, default=str)

    print(f"Results saved to: {output_path}")


if __name__ == "__main__":
    main()
