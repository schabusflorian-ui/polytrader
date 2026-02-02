#!/usr/bin/env python3
"""
Validate paper trading with Agent 08 (time decay) and strategy registration.

Runs one plan_trades cycle with EntryTimingOptimizer and time_decay_strategy
to ensure the pipeline works. Use before or after deploying paper trading.

Usage:
    python scripts/validation/validate_paper_trading_agent08.py
    TEST_DATABASE_URL=sqlite:///./validate_agent08.db python scripts/validation/validate_paper_trading_agent08.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from decimal import Decimal
from pathlib import Path

# Add project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.entry_timing_optimizer import EntryTimingOptimizer
from polytrader.signals.polymarket.trade_planner import TradePlanner

setup_logging()
logger = get_logger(__name__)


async def main() -> int:
    """Run one plan_trades cycle and report."""
    # Use test DB if set; otherwise default database (may need .env)
    db_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "sqlite:///./validate_agent08.db")
    if db_url.startswith("sqlite"):
        from polytrader.data.storage import Database
        db = Database(db_url, echo=False)
        try:
            db.create_tables()
        except Exception as e:
            logger.warning("create_tables_skipped", error=str(e))
    else:
        db = get_database()

    planner = TradePlanner(
        database=db,
        use_new_framework=True,
        entry_timing_optimizer=EntryTimingOptimizer(),
    )

    if planner.strategy_registry.get("time_decay_strategy") is None:
        print("FAIL: time_decay_strategy not registered in TradePlanner")
        return 1
    print("OK: time_decay_strategy registered")

    if planner.entry_timing_optimizer is None:
        print("FAIL: entry_timing_optimizer not set")
        return 1
    print("OK: entry_timing_optimizer set (Agent 08)")

    account_equity = Decimal(os.environ.get("VALIDATE_EQUITY", "10000"))
    orders = await planner.plan_trades(
        account_equity=account_equity,
        max_trades=5,
        min_signal_strength=0.5,
    )

    assert isinstance(orders, list), "plan_trades should return list"
    print(f"OK: plan_trades returned {len(orders)} order(s)")
    if orders:
        for i, o in enumerate(orders[:3]):
            print(f"  Order {i+1}: market_id={o.market_id}, outcome_id={o.outcome_id}")
    print("\nPaper trading validation (Agent 08) passed.")
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
