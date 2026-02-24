#!/usr/bin/env python3
"""
One-shot diagnostic: run one plan_trades() cycle and report orders + skip counters.

Use to root-cause why signals do not turn into orders (e.g. 0 orders on Railway).
Run from repo root with DATABASE_URL set. Optionally set LOG_LEVEL=INFO or DEBUG
to see signal_rejected_execution_validation (rejection_reason) in logs.

Usage:
  python scripts/diagnostic/plan_trades_one_cycle.py
  LOG_LEVEL=INFO python scripts/diagnostic/plan_trades_one_cycle.py
"""

import asyncio
import os
import sys
from decimal import Decimal
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent.parent
src_root = project_root / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

# Minimal logging setup so structlog doesn't complain
os.environ.setdefault("LOG_LEVEL", "INFO")

from polytrader.core.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)


async def main() -> None:
    from polytrader.data.storage import get_database
    from polytrader.signals.polymarket.trade_planner import TradePlanner

    db = get_database()
    planner = TradePlanner(database=db, use_new_framework=True)

    account_equity = Decimal("10000")
    max_trades = 10
    min_signal_strength = 0.05

    logger.info(
        "plan_trades_one_cycle_start",
        account_equity=str(account_equity),
        max_trades=max_trades,
        min_signal_strength=min_signal_strength,
    )
    orders = await planner.plan_trades(
        account_equity=account_equity,
        max_trades=max_trades,
        min_signal_strength=min_signal_strength,
    )

    # Results
    n_orders = len(orders)
    skip_counters = getattr(planner, "_last_plan_trades_skip_counters", None)
    timings = getattr(planner, "_last_plan_trades_timings", None)

    print()
    print("=" * 60)
    print("plan_trades_one_cycle result")
    print("=" * 60)
    print(f"  Planned orders: {n_orders}")
    if skip_counters:
        print("  Skip counters (from last run):")
        for k, v in skip_counters.items():
            print(f"    {k}: {v}")
    if timings:
        print("  Timings (ms):")
        for k, v in timings.items():
            if isinstance(v, (int, float)):
                print(f"    {k}: {v}")
    print("=" * 60)

    if n_orders == 0 and skip_counters:
        print()
        print("  For rejection reasons (no_orderbook, no_liquidity, spread_too_wide, etc.)")
        print("  run with LOG_LEVEL=INFO and look for log lines:")
        print("    signal_rejected_execution_validation  rejection_reason=...")
        print()
        print("  To check orderbook coverage for signal markets (last 12h), run:")
        print("    python3 scripts/diagnostic/check_orderbook_coverage_for_signals.py")
        print()

    if n_orders > 0:
        print("  To execute these orders, use the paper-trading service or call")
        print("  planner.execute_planned_trades(orders, markets) with a markets dict.")
        print()

    return None


if __name__ == "__main__":
    asyncio.run(main())
    sys.exit(0)
