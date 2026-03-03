#!/usr/bin/env python3
"""
Smoke Test: Fast Strategy Elimination.

Runs a single backtest per strategy — no CV, no walk-forward, no category/regime
analysis.  Goal: quickly identify which strategies generate trades and have
directionally positive Sharpe so we can focus full research on survivors only.

Configuration via environment variables:
    RESEARCH_STRATEGIES: Comma-separated strategy names, or "all". Default: all
    RESEARCH_START_DATE: Start date (YYYY-MM-DD). Default: 2024-06-01
    RESEARCH_END_DATE: End date (YYYY-MM-DD). Default: 2024-12-31
    RESEARCH_CAPITAL: Initial capital. Default: 10000
    RESEARCH_MAX_MARKETS: Max markets to test. Default: 20
    RESEARCH_RUN_ID: Run identifier for checkpointing. Default: smoke_default
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import gc
import json
import os
import time
import traceback
from datetime import datetime, timezone
from decimal import Decimal

import psutil

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)

# Strategies that require live-collected data (whale alerts, insider signals)
STRATEGIES_EXCLUDED_FROM_BACKTEST = frozenset({
    "insider_signal",
    "whale_following",
    "whale_following_enhanced",
    "triangular_arbitrage",
})


# =============================================================================
# Checkpoint (reused from run_research_railway.py)
# =============================================================================

class Checkpoint:
    """Database-backed checkpoint for smoke test progress."""

    RUN_ID = os.environ.get("RESEARCH_RUN_ID", "smoke_default")

    def __init__(self, db):
        self.db = db
        self.completed_strategies: set[str] = set()
        self.results: list[dict] = []
        self._ensure_table()
        self._load()

    def _ensure_table(self):
        from sqlalchemy import text
        create_sql = """
        CREATE TABLE IF NOT EXISTS research_checkpoint (
            id SERIAL PRIMARY KEY,
            run_id VARCHAR(255) NOT NULL,
            strategy_name VARCHAR(255) NOT NULL,
            result_json JSONB,
            completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_checkpoint_run_strategy UNIQUE (run_id, strategy_name)
        )
        """
        try:
            with self.db.session() as session:
                session.execute(text(create_sql))
                session.commit()
        except Exception:
            pass  # Table likely exists

    def _load(self):
        from sqlalchemy import text
        try:
            with self.db.session() as session:
                result = session.execute(
                    text("SELECT strategy_name, result_json FROM research_checkpoint WHERE run_id = :run_id"),
                    {"run_id": self.RUN_ID},
                )
                for row in result.fetchall():
                    self.completed_strategies.add(row[0])
                    if row[1]:
                        self.results.append(row[1])
                if self.completed_strategies:
                    logger.warning("checkpoint_loaded", run_id=self.RUN_ID, completed=len(self.completed_strategies))
        except Exception as e:
            logger.warning("checkpoint_load_failed", error=str(e))

    def mark_completed(self, strategy_name: str, result_summary: dict):
        from sqlalchemy import text
        self.completed_strategies.add(strategy_name)
        self.results.append(result_summary)
        try:
            with self.db.session() as session:
                session.execute(
                    text("""
                        INSERT INTO research_checkpoint (run_id, strategy_name, result_json)
                        VALUES (:run_id, :strategy_name, :result_json)
                        ON CONFLICT (run_id, strategy_name)
                        DO UPDATE SET result_json = :result_json, completed_at = NOW()
                    """),
                    {"run_id": self.RUN_ID, "strategy_name": strategy_name, "result_json": json.dumps(result_summary)},
                )
                session.commit()
        except Exception as e:
            logger.error("checkpoint_save_failed", error=str(e))

    def is_completed(self, strategy_name: str) -> bool:
        return strategy_name in self.completed_strategies


# =============================================================================
# Strategy Resolution
# =============================================================================

def resolve_strategies(spec: str) -> list[str]:
    """Resolve strategy spec to list of names."""
    registry = get_default_registry()
    all_names = registry.list_strategies()

    if spec.lower() == "all":
        names = [n for n in all_names if n not in STRATEGIES_EXCLUDED_FROM_BACKTEST]
    else:
        names = [n.strip() for n in spec.split(",") if n.strip()]

    # Validate
    valid = []
    for name in names:
        if name in STRATEGIES_EXCLUDED_FROM_BACKTEST:
            logger.warning("strategy_excluded", name=name, reason="requires live data")
            continue
        if name not in all_names:
            logger.warning("strategy_not_found", name=name)
            continue
        valid.append(name)

    return valid


# =============================================================================
# Smoke Test Runner
# =============================================================================

def run_smoke_test():
    """Run single-backtest smoke test for each strategy."""

    # Config from env
    strategies_spec = os.environ.get("RESEARCH_STRATEGIES", "all")
    start_date_str = os.environ.get("RESEARCH_START_DATE", "2024-06-01")
    end_date_str = os.environ.get("RESEARCH_END_DATE", "2024-12-31")
    initial_capital = Decimal(os.environ.get("RESEARCH_CAPITAL", "10000"))
    max_markets = int(os.environ.get("RESEARCH_MAX_MARKETS", "20"))
    memory_limit_mb = int(os.environ.get("RESEARCH_MEMORY_LIMIT_MB", "7000"))

    start_date = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end_date = datetime.strptime(end_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)

    # Resolve strategies
    strategy_names = resolve_strategies(strategies_spec)
    if not strategy_names:
        logger.error("no_strategies_resolved", spec=strategies_spec)
        return

    # Database + checkpoint
    db = get_database()
    checkpoint = Checkpoint(db)

    # Filter already completed
    remaining = [n for n in strategy_names if not checkpoint.is_completed(n)]

    print("=" * 80)
    print("SMOKE TEST: Fast Strategy Elimination")
    print("=" * 80)
    print(f"Period: {start_date_str} to {end_date_str}")
    print(f"Strategies: {len(remaining)} remaining of {len(strategy_names)} total")
    print(f"Markets: {max_markets}")
    print(f"Capital: ${float(initial_capital):,.0f}")
    print(f"Run ID: {Checkpoint.RUN_ID}")
    print(f"Memory Limit: {memory_limit_mb}MB")
    print()

    # Backtest config optimized for speed
    backtest_config = BacktestConfig(
        timeframe=Timeframe.HOUR_1,
        timestep_minutes=60,
        slippage_bps=20,
        fee_rate=Decimal("0.025"),
        gas_fee_per_trade=Decimal("0.05"),
        enable_slippage=True,
        enable_fees=True,
        enable_gas_fees=True,
        enable_factors=False,
        enable_intelligence=False,
        enable_indicators=False,
        use_event_driven_stepping=True,
        use_ohlcv_orderbook_proxy=True,
        min_confidence=0.05,
        direction_threshold=0.05,
        max_ohlcv_bars=200,  # Truncate for speed
    )

    registry = get_default_registry()
    results_table = []

    for i, strategy_name in enumerate(remaining):
        mem_mb = psutil.Process().memory_info().rss / 1024 / 1024

        logger.warning(
            "smoke_test_starting",
            strategy=strategy_name,
            progress=f"{i + 1}/{len(remaining)}",
            memory_mb=round(mem_mb, 1),
        )

        print(f"\n[{i + 1}/{len(remaining)}] Testing: {strategy_name}")
        print("-" * 60)

        t0 = time.time()
        result_summary = {
            "name": strategy_name,
            "mode": "smoke_test",
            "max_markets": max_markets,
            "period": f"{start_date_str} to {end_date_str}",
        }

        try:
            # Create strategy
            strategy = registry.create_instance(strategy_name)

            # Create engine (fresh per strategy to avoid memory leak)
            engine = BacktestEngine(database=db, config=backtest_config)

            # Run single backtest
            bt_result = engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                max_markets=max_markets,
            )

            elapsed = time.time() - t0

            # Extract key metrics
            result_summary.update({
                "passed": bt_result.total_trades > 0 and bt_result.sharpe_ratio > 0,
                "total_trades": bt_result.total_trades,
                "sharpe": round(bt_result.sharpe_ratio, 4),
                "return_pct": round(bt_result.total_return_pct, 2),
                "win_rate": round(bt_result.win_rate, 4),
                "max_drawdown": round(float(bt_result.max_drawdown), 4),
                "final_equity": round(float(bt_result.final_equity), 2),
                "elapsed_seconds": round(elapsed, 1),
            })

            # Log signal funnel if available
            if bt_result.signal_funnel:
                funnel = bt_result.signal_funnel
                result_summary["funnel"] = {
                    "markets_evaluated": funnel.markets_evaluated,
                    "strategy_calls": funnel.strategy_calls,
                    "raw_signals": funnel.raw_signals_generated,
                    "orders_created": funnel.orders_created,
                    "fills_executed": funnel.fills_executed,
                }
                if hasattr(funnel, "rejection_reasons") and funnel.rejection_reasons:
                    # Top 5 rejection reasons
                    sorted_reasons = sorted(funnel.rejection_reasons.items(), key=lambda x: -x[1])[:5]
                    result_summary["top_rejections"] = {k: v for k, v in sorted_reasons}

            results_table.append(result_summary)

            verdict = "PASS" if result_summary["passed"] else "FAIL"
            print(f"  Result: {verdict} | Trades: {bt_result.total_trades} | Sharpe: {bt_result.sharpe_ratio:.3f} | Return: {bt_result.total_return_pct:.1f}% | Time: {elapsed:.0f}s")

        except Exception as e:
            elapsed = time.time() - t0
            result_summary.update({
                "passed": False,
                "error": str(e),
                "traceback": traceback.format_exc()[-500:],
                "elapsed_seconds": round(elapsed, 1),
            })
            results_table.append(result_summary)
            print(f"  ERROR: {e}")
            logger.error("smoke_test_strategy_error", strategy=strategy_name, error=str(e), exc_info=True)

        finally:
            # Save checkpoint immediately
            checkpoint.mark_completed(strategy_name, result_summary)

            # Clean up engine to free memory
            if "engine" in dir():
                if hasattr(engine, "data_provider") and engine.data_provider:
                    engine.data_provider.clear_prefetch()
                del engine

            gc.collect()

            # Memory guard
            mem_mb = psutil.Process().memory_info().rss / 1024 / 1024
            if mem_mb > memory_limit_mb:
                logger.warning("memory_limit_approaching", memory_mb=round(mem_mb, 1), limit_mb=memory_limit_mb)
                gc.collect()

    # =================================================================
    # Summary Table
    # =================================================================
    print("\n" + "=" * 80)
    print("SMOKE TEST RESULTS")
    print("=" * 80)
    print(f"{'Strategy':<35} {'Trades':>7} {'Sharpe':>8} {'Return%':>8} {'WinRate':>8} {'Verdict':>8}")
    print("-" * 80)

    # Sort by Sharpe descending
    sorted_results = sorted(results_table, key=lambda r: r.get("sharpe", -999), reverse=True)
    for r in sorted_results:
        if "error" in r:
            print(f"{r['name']:<35} {'ERROR':>7} {'':>8} {'':>8} {'':>8} {'FAIL':>8}")
        else:
            verdict = "PASS" if r.get("passed") else "FAIL"
            print(f"{r['name']:<35} {r.get('total_trades', 0):>7} {r.get('sharpe', 0):>8.3f} {r.get('return_pct', 0):>7.1f}% {r.get('win_rate', 0):>7.1f}% {verdict:>8}")

    print("-" * 80)

    # Triage summary
    passed = [r for r in sorted_results if r.get("passed")]
    zero_trades = [r for r in sorted_results if r.get("total_trades", 0) == 0 and "error" not in r]
    errors = [r for r in sorted_results if "error" in r]
    failed = [r for r in sorted_results if not r.get("passed") and "error" not in r and r.get("total_trades", 0) > 0]

    print(f"\nPromote to Stage 2 (Sharpe > 0, trades > 0): {len(passed)}")
    for r in passed:
        print(f"  + {r['name']} (Sharpe={r['sharpe']:.3f}, trades={r['total_trades']})")

    if zero_trades:
        print(f"\nKill — 0 trades: {len(zero_trades)}")
        for r in zero_trades:
            print(f"  - {r['name']}")

    if failed:
        print(f"\nKill — negative Sharpe: {len(failed)}")
        for r in failed:
            print(f"  - {r['name']} (Sharpe={r.get('sharpe', 0):.3f}, trades={r.get('total_trades', 0)})")

    if errors:
        print(f"\nErrors: {len(errors)}")
        for r in errors:
            print(f"  ! {r['name']}: {r.get('error', 'unknown')[:80]}")

    logger.warning(
        "smoke_test_complete",
        total=len(sorted_results),
        passed=len(passed),
        zero_trades=len(zero_trades),
        negative_sharpe=len(failed),
        errors=len(errors),
    )


if __name__ == "__main__":
    run_smoke_test()
