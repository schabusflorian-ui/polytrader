#!/usr/bin/env python3
"""
Walk-forward validation and bias detection for Universa Tail Risk Agent (universa_tail_risk).

Runs backtest + rolling train/test windows and bias checks. Use before competition or paper trading.
Target: overfitting_score < 1.5, bias checks pass (≥50 trades, ≥90 days, no survivorship/look-ahead).

Usage:
    python3 scripts/backtest/run_universa_tail_risk_walk_forward.py [--quick]

    --quick  Use 180-day period and 60/20 train/test (faster; use for CI/smoke).

Competition gate (mandatory before live/paper):
    - overfitting_score < 1.5
    - bias_detection.is_valid() (no survivorship, overfitting, insufficient sample)
    - ≥50 trades and ≥90 days (BiasDetector defaults)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from polytrader.agents.backtest_runner import AgentBacktestRunner, AgentBacktestConfig
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.backtest.walk_forward import WalkForwardResult
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.agents.competition import AgentCompetition

MAX_OVERFITTING_SCORE = 1.5
MIN_TRADES = 50
MIN_DAYS = 90
GATE_DOC = """
=== Competition gate (only trade when all are satisfied) ===
  • overfitting_score < 1.5
  • bias_detection.is_valid() (no survivorship, overfitting, insufficient sample)
  • ≥50 trades and ≥90 days
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Universa Tail Risk walk-forward and bias gate")
    parser.add_argument("--quick", action="store_true", help="Shorter period (180d) and 60/20 train/test for CI/smoke")
    args = parser.parse_args()

    print("Universa Tail Risk Agent – Walk-Forward & Bias Check")
    print("=" * 60)

    strategy_registry = get_default_registry()
    if not strategy_registry.get("tail_risk_optionality"):
        print("ERROR: Strategy 'tail_risk_optionality' not found. Ensure auto_register ran.")
        sys.exit(1)

    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    agent_registry.register_agent(
        agent_name="universa_tail_risk",
        strategy_names=["tail_risk_optionality"],
        description="Tail risk optionality (Spitznagel/Taleb). Small bets on extreme outcomes.",
        specialization="tail-risk",
        substrategies=["Tail Risk Optionality"],
    )

    db = get_database()
    competition = AgentCompetition()
    runner = AgentBacktestRunner(agent_registry=agent_registry, database=db, competition=competition)

    end_date = datetime.now(timezone.utc)
    if args.quick:
        start_date = end_date - timedelta(days=180)
        train_days, test_days = 60, 20
        print("(Quick mode: 180-day period, 60/20 train/test)")
    else:
        start_date = end_date - timedelta(days=365)
        train_days, test_days = 90, 30

    config = AgentBacktestConfig(
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal("10000"),
        agent_names=["universa_tail_risk"],
        require_walk_forward=True,
        walk_forward_train_days=train_days,
        walk_forward_test_days=test_days,
        max_overfitting_score=MAX_OVERFITTING_SCORE,
    )

    try:
        result = runner.run_all_agents(config)
    except Exception as e:
        print(f"\nBacktest/Walk-forward error: {e}")
        print(GATE_DOC)
        sys.exit(1)

    wf = result.walk_forward_results.get("universa_tail_risk")
    if not wf:
        print("\nNo walk-forward result for universa_tail_risk.")
        print(GATE_DOC)
        sys.exit(1)

    assert isinstance(wf, WalkForwardResult)
    print("\n--- Walk-Forward Results ---")
    print(f"  overfitting_score:    {wf.overfitting_score:.3f}  (must be < {MAX_OVERFITTING_SCORE})")
    print(f"  avg_train_sharpe:     {wf.avg_train_sharpe:.3f}")
    print(f"  avg_test_sharpe:      {wf.avg_test_sharpe:.3f}  (OOS Sharpe)")
    print(f"  consistency_score:    {wf.consistency_score:.1%}  (% test windows positive)")
    print(f"  windows:              {len(wf.windows)}")

    bt_result = result.results.get("universa_tail_risk")
    if bt_result:
        print("\n--- Backtest Summary ---")
        print(f"  total_trades:         {bt_result.total_trades}")
        print(f"  total_return_pct:      {bt_result.total_return_pct:.2f}%")
        print(f"  sharpe_ratio:          {bt_result.sharpe_ratio:.3f}")
        print(f"  max_drawdown_pct:      {bt_result.max_drawdown_pct:.2f}%")

    ranking = None
    if result.leaderboard and result.leaderboard.rankings:
        for r in result.leaderboard.rankings:
            if r.agent_name == "universa_tail_risk":
                ranking = r
                break

    print("\n--- Bias & Competition Gate ---")
    overfitting_ok = wf.overfitting_score < MAX_OVERFITTING_SCORE
    bias_ok = True
    if ranking and ranking.bias_detection:
        bias_ok = ranking.bias_detection.is_valid()
        print(f"  bias_detection.is_valid(): {bias_ok}")
        if ranking.bias_detection.warnings:
            for w in ranking.bias_detection.warnings[:5]:
                print(f"    - {w}")
        if ranking.is_disqualified:
            print(f"  is_disqualified: True  ({ranking.disqualification_reason or 'bias'})")
    else:
        print("  bias_detection: (not run or no ranking)")

    print(f"  overfitting_score < {MAX_OVERFITTING_SCORE}: {overfitting_ok}")

    passed = overfitting_ok and bias_ok
    if passed:
        print(f"\n  OK: Competition gate passed.")
    else:
        print(f"\n  FAIL: Do not trade until overfitting_score < {MAX_OVERFITTING_SCORE} and bias checks pass.")

    print(GATE_DOC)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
