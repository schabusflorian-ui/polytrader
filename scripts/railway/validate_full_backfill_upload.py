#!/usr/bin/env python3
"""
Validate full backfill data upload to Railway.

Checks:
1. Row counts match expected values (local vs Railway)
2. No orphaned records (foreign key integrity)
3. Price data valid (0-1 range, OHLC consistent)
4. Backtest-readiness (sufficient bars per market)

Usage:
    railway run python scripts/railway/validate_full_backfill_upload.py
    python scripts/railway/validate_full_backfill_upload.py --verbose
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import argparse
import os
from datetime import datetime, timezone
from sqlalchemy import select, func, and_, text
from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def get_railway_database():
    """Get Railway database connection from environment."""
    railway_db_url = os.environ.get("DATABASE_URL")
    if not railway_db_url:
        raise ValueError(
            "DATABASE_URL environment variable not set. "
            "Are you running with 'railway run'?"
        )
    return Database(railway_db_url)


def validate_row_counts(local_db: Database, railway_db: Database) -> dict:
    """Compare row counts between local and Railway databases."""
    logger.info("validating_row_counts")

    def count_records(db: Database, table_name: str) -> int:
        with db.session() as session:
            if table_name == "markets":
                return session.query(func.count(MarketModel.id)).scalar()
            elif table_name == "outcomes":
                return session.query(func.count(OutcomeModel.id)).scalar()
            elif table_name == "ohlcv_bars":
                return session.query(func.count(OHLCVBarModel.id)).scalar()

    results = {}
    for table in ["markets", "outcomes", "ohlcv_bars"]:
        local_count = count_records(local_db, table)
        railway_count = count_records(railway_db, table)
        match = local_count == railway_count

        results[table] = {
            "local": local_count,
            "railway": railway_count,
            "match": match,
            "status": "✓" if match else "✗",
        }

        logger.info(
            f"row_count_{table}",
            local=local_count,
            railway=railway_count,
            match=match,
        )

    return results


def validate_foreign_keys(db: Database) -> dict:
    """Check for orphaned records in Railway database."""
    logger.info("validating_foreign_keys")

    with db.session() as session:
        # Orphaned outcomes (market_id not in markets)
        orphaned_outcomes = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM outcomes o
            WHERE NOT EXISTS (SELECT 1 FROM markets m WHERE m.id = o.market_id)
        """
            )
        ).scalar()

        # Orphaned OHLCV bars (market_id not in markets)
        orphaned_bars_market = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM ohlcv_bars b
            WHERE NOT EXISTS (SELECT 1 FROM markets m WHERE m.id = b.market_id)
        """
            )
        ).scalar()

        # Orphaned OHLCV bars (outcome_id not in outcomes)
        orphaned_bars_outcome = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM ohlcv_bars b
            WHERE NOT EXISTS (SELECT 1 FROM outcomes o WHERE o.id = b.outcome_id)
        """
            )
        ).scalar()

        total_orphans = (
            orphaned_outcomes + orphaned_bars_market + orphaned_bars_outcome
        )

        result = {
            "orphaned_outcomes": orphaned_outcomes,
            "orphaned_bars_market": orphaned_bars_market,
            "orphaned_bars_outcome": orphaned_bars_outcome,
            "total_orphans": total_orphans,
            "status": "✓" if total_orphans == 0 else "✗",
        }

    logger.info("foreign_keys_validated", **result)
    return result


def validate_price_data(db: Database) -> dict:
    """Verify price constraints in Railway database."""
    logger.info("validating_price_data")

    with db.session() as session:
        # Prices outside 0-1 range
        invalid_prices = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM ohlcv_bars
            WHERE (open < 0 OR open > 1 OR high < 0 OR high > 1
                   OR low < 0 OR low > 1 OR close < 0 OR close > 1)
        """
            )
        ).scalar()

        # OHLC inconsistencies (high < low, etc.)
        ohlc_violations = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM ohlcv_bars
            WHERE (high < low OR high < open OR high < close
                   OR low > open OR low > close)
        """
            )
        ).scalar()

        total_violations = invalid_prices + ohlc_violations

        result = {
            "invalid_prices": invalid_prices,
            "ohlc_violations": ohlc_violations,
            "total_violations": total_violations,
            "status": "✓" if total_violations == 0 else "✗",
        }

    logger.info("price_data_validated", **result)
    return result


def validate_backtest_readiness(db: Database) -> dict:
    """Ensure sufficient data for backtesting."""
    logger.info("validating_backtest_readiness")

    with db.session() as session:
        # Count markets with >= 100 bars
        markets_with_sufficient_data = session.execute(
            text(
                """
            SELECT COUNT(DISTINCT market_id)
            FROM (
                SELECT market_id, COUNT(*) as bar_count
                FROM ohlcv_bars
                GROUP BY market_id
                HAVING COUNT(*) >= 100
            ) subquery
        """
            )
        ).scalar()

        # Total markets with any data
        total_markets_with_data = session.execute(
            text(
                """
            SELECT COUNT(DISTINCT market_id)
            FROM ohlcv_bars
        """
            )
        ).scalar()

        backtest_ready = markets_with_sufficient_data >= 50

        result = {
            "markets_with_100_plus_bars": markets_with_sufficient_data,
            "total_markets_with_data": total_markets_with_data,
            "backtest_ready": backtest_ready,
            "status": "✓" if backtest_ready else "✗",
        }

    logger.info("backtest_readiness_validated", **result)
    return result


def validate_data_completeness(db: Database) -> dict:
    """Check that each market has associated outcomes and OHLCV data."""
    logger.info("validating_data_completeness")

    with db.session() as session:
        # Markets without outcomes
        markets_without_outcomes = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM markets m
            WHERE NOT EXISTS (SELECT 1 FROM outcomes o WHERE o.market_id = m.id)
        """
            )
        ).scalar()

        # Outcomes without OHLCV data
        outcomes_without_data = session.execute(
            text(
                """
            SELECT COUNT(*)
            FROM outcomes o
            WHERE NOT EXISTS (SELECT 1 FROM ohlcv_bars b WHERE b.outcome_id = o.id)
        """
            )
        ).scalar()

        result = {
            "markets_without_outcomes": markets_without_outcomes,
            "outcomes_without_data": outcomes_without_data,
            "status": "✓"
            if (markets_without_outcomes == 0 and outcomes_without_data == 0)
            else "⚠",
        }

    logger.info("data_completeness_validated", **result)
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Validate full backfill data upload to Railway"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show detailed output"
    )
    args = parser.parse_args()

    print("=" * 80)
    print("FULL BACKFILL DATA VALIDATION")
    print("=" * 80)
    print()

    # Get database connections
    try:
        local_db = get_database()
        print(f"✓ Connected to local database")
    except Exception as e:
        print(f"✗ Failed to connect to local database: {e}")
        sys.exit(1)

    try:
        railway_db = get_railway_database()
        print(f"✓ Connected to Railway database")
    except Exception as e:
        print(f"✗ Failed to connect to Railway database: {e}")
        print()
        print("Make sure you're running with: railway run python ...")
        sys.exit(1)

    print()

    all_tests = []

    # Test 1: Row counts
    print("[1/5] Validating row counts...")
    counts = validate_row_counts(local_db, railway_db)
    for table, result in counts.items():
        status_str = "PASS" if result["match"] else "FAIL"
        print(
            f"   {result['status']} {table:12s}: local {result['local']:>7,}, railway {result['railway']:>7,} [{status_str}]"
        )
        all_tests.append(result["match"])
    print()

    # Test 2: Foreign keys
    print("[2/5] Validating foreign key integrity...")
    fks = validate_foreign_keys(railway_db)
    print(f"   {fks['status']} Orphaned outcomes: {fks['orphaned_outcomes']}")
    print(f"   {fks['status']} Orphaned bars (market FK): {fks['orphaned_bars_market']}")
    print(
        f"   {fks['status']} Orphaned bars (outcome FK): {fks['orphaned_bars_outcome']}"
    )
    print(f"   {fks['status']} Total orphaned records: {fks['total_orphans']}")
    all_tests.append(fks["total_orphans"] == 0)
    print()

    # Test 3: Price data
    print("[3/5] Validating price constraints...")
    prices = validate_price_data(railway_db)
    print(f"   {prices['status']} Invalid price ranges: {prices['invalid_prices']}")
    print(f"   {prices['status']} OHLC violations: {prices['ohlc_violations']}")
    print(f"   {prices['status']} Total violations: {prices['total_violations']}")
    all_tests.append(prices["total_violations"] == 0)
    print()

    # Test 4: Data completeness
    print("[4/5] Validating data completeness...")
    completeness = validate_data_completeness(railway_db)
    print(
        f"   {completeness['status']} Markets without outcomes: {completeness['markets_without_outcomes']}"
    )
    print(
        f"   {completeness['status']} Outcomes without OHLCV data: {completeness['outcomes_without_data']}"
    )
    all_tests.append(completeness["status"] == "✓")
    print()

    # Test 5: Backtest readiness
    print("[5/5] Validating backtest readiness...")
    readiness = validate_backtest_readiness(railway_db)
    print(
        f"   {readiness['status']} Total markets with data: {readiness['total_markets_with_data']}"
    )
    print(
        f"   {readiness['status']} Markets with >= 100 bars: {readiness['markets_with_100_plus_bars']}"
    )
    print(f"   {readiness['status']} Backtest ready: {readiness['backtest_ready']}")
    all_tests.append(readiness["backtest_ready"])
    print()

    # Summary
    print("=" * 80)
    if all(all_tests):
        print("✓ ALL VALIDATIONS PASSED")
        print()
        print("Railway database is ready for backtesting!")
        print()
        print("Next steps:")
        print("  1. Run backtest against Railway database")
        print("  2. Monitor progress and results")
        print()
        sys.exit(0)
    else:
        print("✗ SOME VALIDATIONS FAILED")
        print()
        print("Please review the errors above before running backtest.")
        print()
        sys.exit(1)


if __name__ == "__main__":
    main()
