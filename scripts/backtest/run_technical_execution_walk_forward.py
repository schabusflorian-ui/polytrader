#!/usr/bin/env python3
"""
Walk-forward validation for Technical Execution Agent (technical_pattern_recognition).

Runs rolling train/test windows and computes overfitting_score and OOS Sharpe.
Only trade this strategy when overfitting_score < 1.5 and OOS Sharpe meets your bar.

Usage:
    python3 scripts/backtest/run_technical_execution_walk_forward.py

OOS gate (mandatory before live/paper):
    - overfitting_score < 1.5 (train/test performance ratio)
    - avg_test_sharpe (OOS Sharpe) above your threshold (e.g. > 0.5 or > 1.0)
    - consistency_score (%% of test windows positive) reasonable (e.g. > 50%)
"""

from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from polytrader.agents.backtest_runner import AgentBacktestRunner, AgentBacktestConfig
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.backtest.walk_forward import WalkForwardResult
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
    register_technical_execution_strategies,
)

MAX_OVERFITTING_SCORE = 1.5
OOS_GATE_DOC = """
=== OOS GATE (only trade when all are satisfied) ===
  • overfitting_score < 1.5
  • avg_test_sharpe (OOS Sharpe) above your threshold (e.g. > 0.5)
  • consistency_score (%% of test windows with positive return) e.g. > 50%%
"""


def main() -> None:
    print("Technical Execution Agent – Walk-Forward Validation")
    print("=" * 60)

    strategy_registry = StrategyRegistry()
    register_technical_execution_strategies(strategy_registry)

    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    agent_registry.register_agent(
        agent_name="technical_execution",
        strategy_names=["technical_pattern_recognition"],
        description="Technical edge and execution optimization",
        specialization="technical",
        substrategies=["Technical Pattern Recognition"],
    )

    db = get_database()
    runner = AgentBacktestRunner(agent_registry=agent_registry, database=db)

    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=365)

    config = AgentBacktestConfig(
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal("10000"),
        agent_names=["technical_execution"],
        require_walk_forward=True,
        walk_forward_train_days=90,
        walk_forward_test_days=30,
        max_overfitting_score=MAX_OVERFITTING_SCORE,
    )

    try:
        result = runner.run_all_agents(config)
        wf = result.walk_forward_results.get("technical_execution")
    except Exception as e:
        print(f"\nBacktest/Walk-forward error (fix backtest engine if needed): {e}")
        print(OOS_GATE_DOC)
        sys.exit(1)

    if not wf:
        print("\nNo walk-forward result for technical_execution.")
        print(OOS_GATE_DOC)
        sys.exit(1)

    assert isinstance(wf, WalkForwardResult)
    print("\n--- Walk-Forward Results ---")
    print(f"  overfitting_score:    {wf.overfitting_score:.3f}  (must be < {MAX_OVERFITTING_SCORE})")
    print(f"  avg_train_sharpe:     {wf.avg_train_sharpe:.3f}")
    print(f"  avg_test_sharpe:     {wf.avg_test_sharpe:.3f}  (OOS Sharpe)")
    print(f"  consistency_score:   {wf.consistency_score:.1%}  (%% test windows positive)")
    print(f"  avg_train_return:     {wf.avg_train_return}")
    print(f"  avg_test_return:      {wf.avg_test_return}")
    print(f"  windows:             {len(wf.windows)}")

    passed = wf.overfitting_score < MAX_OVERFITTING_SCORE
    print("\n--- OOS gate ---")
    if passed:
        print(f"  OK: overfitting_score {wf.overfitting_score:.3f} < {MAX_OVERFITTING_SCORE}")
    else:
        print(f"  FAIL: overfitting_score {wf.overfitting_score:.3f} >= {MAX_OVERFITTING_SCORE} – do not trade until improved.")

    print(OOS_GATE_DOC)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
