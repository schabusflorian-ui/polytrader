#!/usr/bin/env python3
"""
Run Step 2: Full pipeline (TradePlanner -> IntegratedStrategyEvaluator -> signal_to_order).

Exercises the path that produces integrated_evaluator_skip / signal_skipped_by_integrated_evaluation
and no_recommended_position_size logs.

Requires: Open markets in the DB (MarketRepository.list_open). TradePlanner loads markets from
the database and filters by min_liquidity, min_volume_24h, time_to_close. If markets_filtered_basic
count=0, seed the DB (e.g. run market ingestion or sync from Gamma) then re-run this script.
"""

import asyncio
import sys
from pathlib import Path

# Project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from decimal import Decimal

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.trade_planner import TradePlanner

setup_logging()
logger = get_logger(__name__)


async def main():
    database = get_database()
    planner = TradePlanner(
        database=database,
        use_new_framework=True,
        enable_factor_analysis=False,  # faster; factor filtering can hide markets
    )
    logger.info("step2_full_pipeline_start", message="Calling plan_trades (TradePlanner path)")
    orders = await planner.plan_trades(
        account_equity=Decimal("10000"),
        max_trades=10,
        min_signal_strength=0.3,
    )
    logger.info("step2_full_pipeline_done", orders_count=len(orders))
    print(f"\nStep 2 result: {len(orders)} orders planned.")
    print("Check logs for: integrated_evaluator_skip, signal_skipped_by_integrated_evaluation, no_recommended_position_size")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
