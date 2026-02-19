#!/usr/bin/env python3
"""
Validated backtest runner with pre-flight data quality checks.

This script demonstrates best practices for running backtests:
1. Validate data quality before running
2. Filter inactive/poor quality markets
3. Verify no outcome mismatches after running
4. Save validated results with quality metadata

Usage:
    python scripts/backtest/run_validated_backtest.py
"""

import json
import os
import sys
from datetime import datetime
from decimal import Decimal

from polytrader.backtest import (
    BacktestEngine,
    BacktestConfig,
    DataProvider,
    DataValidator,
)
from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.models_polymarket import Market
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)

# Configuration
START_DATE = datetime(2026, 1, 15)
END_DATE = datetime(2026, 1, 25)
INITIAL_CAPITAL = Decimal("10000")
TIMEFRAME = Timeframe.HOUR_1

# Data quality thresholds
MIN_VOLUME_RATIO = 0.5  # At least 50% bars with real trades
MIN_BARS = 10  # At least 10 OHLCV bars
MIN_PRICE_MOVEMENT = 0.01  # At least 1% price range


def detect_outcome_mismatches(result) -> int:
    """Detect trades where entry/exit used different outcomes."""
    mismatches = 0

    for trade in result.trades:
        if trade.entry_price and trade.exit_price:
            entry = float(trade.entry_price)
            exit = float(trade.exit_price)

            # Binary markets: <0.5 = NO, >=0.5 = YES
            entry_side = "NO" if entry < 0.50 else "YES"
            exit_side = "NO" if exit < 0.50 else "YES"

            if entry_side != exit_side:
                mismatches += 1
                logger.warning(
                    "outcome_mismatch_detected",
                    market_id=trade.market_id,
                    entry_price=entry,
                    exit_price=exit,
                    entry_side=entry_side,
                    exit_side=exit_side,
                )

    return mismatches


def main():
    """Run validated backtest."""
    print("=" * 80)
    print("VALIDATED BACKTEST RUNNER")
    print("=" * 80)

    db = get_database()

    # ========================================================================
    # STEP 1: Load candidate markets
    # ========================================================================
    print("\nStep 1: Loading candidate markets...")

    # Example: Load from saved list
    # You would replace this with your market selection logic
    try:
        with open("reports/markets_jan_2026_ACTIVE.json") as f:
            data = json.load(f)
            candidate_market_ids = data["market_ids"]
    except FileNotFoundError:
        # Fallback: Query database for markets with data
        print("No market list found, querying database...")
        with db.session() as session:
            from sqlalchemy import text

            query = text("""
                SELECT DISTINCT o.market_id
                FROM ohlcv_bars o
                WHERE o.timeframe = '1h'
                    AND o.timestamp >= :start_date
                    AND o.timestamp <= :end_date
                GROUP BY o.market_id
                HAVING COUNT(*) >= 10
                LIMIT 20
            """)
            result = session.execute(
                query, {"start_date": START_DATE, "end_date": END_DATE}
            )
            candidate_market_ids = [row[0] for row in result]

    print(f"Loaded {len(candidate_market_ids)} candidate markets")

    # ========================================================================
    # STEP 2: Validate data quality
    # ========================================================================
    print("\nStep 2: Validating data quality...")

    validator = DataValidator(db)
    usable_market_ids, quality_report = validator.filter_usable_markets(
        candidate_market_ids,
        START_DATE,
        END_DATE,
        timeframe="1h",
        min_volume_ratio=MIN_VOLUME_RATIO,
        min_bars=MIN_BARS,
    )

    # Print quality report
    print("\n" + quality_report.summary())

    # Save quality report
    report_path = f"reports/data_quality_{START_DATE.date()}_to_{END_DATE.date()}.json"
    os.makedirs("reports", exist_ok=True)  # Ensure directory exists
    with open(report_path, "w") as f:
        json.dump(
            {
                "date_range": f"{START_DATE.date()} to {END_DATE.date()}",
                "candidate_markets": len(candidate_market_ids),
                "usable_markets": quality_report.usable_markets,
                "active_markets": quality_report.active_markets,
                "inactive_markets": quality_report.inactive_markets,
                "multi_outcome_markets": quality_report.multi_outcome_markets,
                "issues": quality_report.issues_by_type,
                "market_ids": usable_market_ids,
            },
            f,
            indent=2,
        )
    print(f"\nQuality report saved to: {report_path}")

    # Check if enough markets passed validation
    if len(usable_market_ids) == 0:
        print("\n🚨 ERROR: No markets passed quality validation")
        print("Check your data or lower quality thresholds")
        sys.exit(1)

    filtered_count = len(candidate_market_ids) - len(usable_market_ids)
    if filtered_count > len(candidate_market_ids) * 0.2:
        print(f"\n⚠️  WARNING: {filtered_count} markets filtered ({filtered_count/len(candidate_market_ids)*100:.1f}%)")
        print("Review quality report before proceeding")

        # Uncomment to require manual approval
        # response = input("\nContinue with filtered markets? [y/N]: ")
        # if response.lower() != 'y':
        #     print("Backtest cancelled")
        #     sys.exit(0)

    # ========================================================================
    # STEP 3: Load validated markets
    # ========================================================================
    print(f"\nStep 3: Loading {len(usable_market_ids)} validated markets...")

    with db.session() as session:
        market_repo = MarketRepository(session)
        markets = []
        for market_id in usable_market_ids:
            db_market = market_repo.get(market_id)
            if db_market:
                markets.append(
                    Market(
                        id=db_market.id,
                        slug=db_market.slug,
                        question=db_market.question,
                        description=db_market.description,
                        category=db_market.category,
                        status=db_market.status,
                        market_type=db_market.market_type,
                        start_date=db_market.start_date,
                        end_date=db_market.end_date,
                        resolution_date=db_market.resolution_date,
                        resolved_outcome_id=db_market.resolved_outcome_id,
                        volume_total=db_market.volume_total,
                        volume_24h=db_market.volume_24h,
                        liquidity=db_market.liquidity,
                    )
                )

    print(f"✓ Loaded {len(markets)} markets")

    # ========================================================================
    # STEP 4: Prefetch data
    # ========================================================================
    print("\nStep 4: Prefetching market data...")

    data_provider = DataProvider(db)
    data_provider.prefetch_market_data(
        market_ids=usable_market_ids,
        start_date=START_DATE,
        end_date=END_DATE,
        timeframes=[TIMEFRAME],
    )

    print("✓ Data prefetched")

    # ========================================================================
    # STEP 5: Configure and run backtest
    # ========================================================================
    print("\nStep 5: Running backtest...")
    print("=" * 80)

    config = BacktestConfig(timeframe=TIMEFRAME, timestep_minutes=60)

    registry = get_default_registry()
    strategy_names = [
        "value_based_market_selection",
        "clear_win_detection",
        "momentum_value_strategy",
        "mean_reversion_value_strategy",
        "contrarian_enhanced",
        "tail_risk_optionality",
    ]
    strategies = [registry.create_instance(name) for name in strategy_names]

    engine = BacktestEngine(database=db, config=config)
    engine.data_provider = data_provider

    result = engine.run_backtest(
        strategies=strategies,
        start_date=START_DATE,
        end_date=END_DATE,
        initial_capital=INITIAL_CAPITAL,
        markets_override=markets,
    )

    # ========================================================================
    # STEP 6: Verify results
    # ========================================================================
    print("\n" + "=" * 80)
    print("STEP 6: VALIDATING RESULTS")
    print("=" * 80)

    # Check for outcome mismatches
    mismatches = detect_outcome_mismatches(result)

    if mismatches > 0:
        print(f"\n🚨 CRITICAL: {mismatches} outcome mismatches detected!")
        print("Position tracking may be broken - DO NOT trust these results")
        sys.exit(1)
    else:
        print("\n✅ No outcome mismatches detected")

    # ========================================================================
    # STEP 7: Display results
    # ========================================================================
    print("\n" + "=" * 80)
    print("VALIDATED BACKTEST RESULTS")
    print("=" * 80)

    print(f"\nMarkets tested: {len(markets)}")
    print(f"Date range: {START_DATE.date()} to {END_DATE.date()}")
    print(f"Initial capital: ${INITIAL_CAPITAL:,.2f}")
    print()
    print(f"Total trades: {result.total_trades}")
    print(f"Final equity: ${result.final_equity:,.2f}")
    print(f"Total return: {result.total_return_pct:.2f}%")
    print()
    print(f"✅ Results validated - no data quality issues detected")
    print("=" * 80)

    # Save results
    results_path = f"reports/backtest_results_{START_DATE.date()}_to_{END_DATE.date()}.json"
    os.makedirs("reports", exist_ok=True)  # Ensure directory exists
    with open(results_path, "w") as f:
        json.dump(
            {
                "date_range": f"{START_DATE.date()} to {END_DATE.date()}",
                "markets": len(markets),
                "initial_capital": float(INITIAL_CAPITAL),
                "final_equity": float(result.final_equity),
                "total_return_pct": float(result.total_return_pct),
                "total_trades": result.total_trades,
                "validation": {
                    "data_quality_passed": True,
                    "outcome_mismatches": mismatches,
                    "active_markets": quality_report.active_markets,
                    "inactive_markets_filtered": quality_report.inactive_markets,
                },
            },
            f,
            indent=2,
        )
    print(f"\nResults saved to: {results_path}")


if __name__ == "__main__":
    main()
