#!/usr/bin/env python3
"""
Agent 09 parameter tuning (post-expert-panel audit).

Use for walk-forward / backtest tuning of:
- min_abs_return_for_signal, min_sharpe_for_signal (entry bar)
- max_strength, max_strength_high_edge, kelly_fraction, max_edge_for_cap (edge/caps)
- skip_range_regime (regime: skip vs scale in range)
- use_vol_scaled_stop, vol_stop_multiplier, vol_stop_floor_pct (vol-scaled stop)

Run backtest with Agent 09 strategies, then vary params and compare Sharpe, drawdown, overfitting_score.
See docs/AGENT_09_IMPROVEMENT_PLAN.md and docs/AGENT_09_EXPERT_PANEL_AUDIT.md.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# Default param grid for tuning (from audit)
PARAM_GRID = {
    "min_abs_return_for_signal": [0.01, 0.015, 0.02],
    "min_sharpe_for_signal": [0.0, 0.2],
    "max_strength": [0.75, 0.85, 0.95],
    "skip_range_regime": [True, False],
    "use_vol_scaled_stop": [False, True],
}


def parse_overrides(overrides: list[str]) -> dict:
    """Parse key=value overrides into a dict (values as strings; caller may cast)."""
    out = {}
    for s in overrides:
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Agent 09 param tuning: list params or pass overrides for backtest."
    )
    parser.add_argument(
        "--list-params",
        action="store_true",
        help="Print key params and suggested ranges, then exit.",
    )
    parser.add_argument(
        "--override",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override default_config (e.g. min_abs_return_for_signal=0.02). Repeat for multiple.",
    )
    parser.add_argument(
        "--run-backtest",
        action="store_true",
        help="Run backtest with overrides (requires DB and backtest CLI).",
    )
    args = parser.parse_args()

    if args.list_params:
        print("Agent 09 tuning params (see docs/AGENT_09_IMPROVEMENT_PLAN.md):")
        for k, vals in PARAM_GRID.items():
            print(f"  {k}: {vals}")
        print("\nStrategy-specific:")
        print("  systematic_risk_parity: min_abs_return_for_signal, min_sharpe_for_signal, max_strength, max_strength_high_edge, use_vol_scaled_stop, vol_stop_multiplier, vol_stop_floor_pct")
        print("  regime_adaptive_systematic: skip_range_regime, trend_strength_threshold, range_regime_scale")
        print("  thorp_quantitative: kelly_fraction, max_edge_for_cap, max_strength, max_strength_high_edge")
        return 0

    overrides = parse_overrides(args.override)
    if not overrides and not args.run_backtest:
        parser.print_help()
        print("\nExample: python scripts/agents/tune_agent09_params.py --override min_abs_return_for_signal=0.02 --list-params")
        return 0

    if args.run_backtest:
        # Defer heavy imports; backtest may need DB
        try:
            from polytrader.backtest import BacktestEngine, BacktestConfig
            from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
            from polytrader.signals.polymarket.strategies.register_agent09_strategies import (
                register_agent09_strategies,
            )
        except ImportError as e:
            print(f"Backtest not available: {e}")
            print("Run with --list-params and tune via your backtest CLI using the overrides above.")
            return 1
        registry = StrategyRegistry()
        register_agent09_strategies(registry)
        # Build config with overrides; run backtest (skeleton - expand with your BacktestConfig)
        print("Override config:", overrides)
        print("Register backtest run with these overrides in your backtest workflow.")
        return 0

    if overrides:
        print("Overrides for default_config:", overrides)
    return 0


if __name__ == "__main__":
    sys.exit(main())
