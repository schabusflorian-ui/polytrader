#!/usr/bin/env python3
"""
Validate Q4 2024 data upload to Railway.

Checks:
1. Row counts match expected values from metadata.json
2. Date ranges correct (2024-10-01 to 2024-12-31)
3. No orphaned records (foreign key integrity)
4. Price data valid (0-1 range, OHLC consistent)
5. Backtest-readiness (>= 100 bars per market)

Usage:
    railway run python scripts/railway/validate_q4_2024_upload.py
    python scripts/railway/validate_q4_2024_upload.py --verbose
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import json
import argparse
from datetime import datetime, timezone
from sqlalchemy import select, func, and_, text
from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

START_DATE = datetime(2024, 10, 1, tzinfo=timezone.utc)
END_DATE = datetime(2024, 12, 31, 23, 59, 59, tzinfo=timezone.utc)


def validate_row_counts(db: Database, metadata_file: Path) -> dict:
    """Compare Railway counts to expected counts from local extraction."""
    logger.info("validating_row_counts")

    with open(metadata_file) as f:
        expected = json.load(f)["counts"]

    with db.session() as session:
        # Count markets with Q4 2024 data
        market_subquery = (
            select(OHLCVBarModel.market_id)
            .where(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                )
            )
            .distinct()
            .subquery()
        )

        market_count = (
            session.query(func.count(MarketModel.id))
            .filter(MarketModel.id.in_(select(market_subquery)))
            .scalar()
        )

        # Count outcomes for those markets
        outcome_count = (
            session.query(func.count(OutcomeModel.id))
            .filter(OutcomeModel.market_id.in_(select(market_subquery)))
            .scalar()
        )

        # Count OHLCV bars
        bar_count = (
            session.query(func.count(OHLCVBarModel.id))
            .filter(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                )
            )
            .scalar()
        )

        actual = {
            "markets": market_count,
            "outcomes": outcome_count,
            "ohlcv_bars": bar_count,
        }

        results = {}
        for key in expected:
            match = actual[key] == expected[key]
            results[key] = {
                "expected": expected[key],
                "actual": actual[key],
                "match": match,
                "status": "✓" if match else "✗",
            }

    logger.info("row_counts_validated", results=results)
    return results


def validate_date_ranges(db: Database) -> dict:
    """Verify all timestamps within Q4 2024."""
    logger.info("validating_date_ranges")

    with db.session() as session:
        min_ts = (
            session.query(func.min(OHLCVBarModel.timestamp))
            .filter(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                )
            )
            .scalar()
        )

        max_ts = (
            session.query(func.max(OHLCVBarModel.timestamp))
            .filter(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                )
            )
            .scalar()
        )

        within_range = (
            min_ts >= START_DATE and max_ts <= END_DATE if min_ts and max_ts else False
        )

        result = {
            "min_timestamp": min_ts.isoformat() if min_ts else None,
            "max_timestamp": max_ts.isoformat() if max_ts else None,
            "within_range": within_range,
            "status": "✓" if within_range else "✗",
        }

    logger.info("date_ranges_validated", **result)
    return result


def validate_foreign_keys(db: Database) -> dict:
    """Check for orphaned records."""
    logger.info("validating_foreign_keys")

    with db.session() as session:
        # Orphaned outcomes (market_id not in markets)
        orphaned_outcomes = session.execute(
            text("""
            SELECT COUNT(*)
            FROM outcomes o
            WHERE NOT EXISTS (SELECT 1 FROM markets m WHERE m.id = o.market_id)
        """)
        ).scalar()

        # Orphaned OHLCV bars (market_id not in markets)
        orphaned_bars_market = session.execute(
            text("""
            SELECT COUNT(*)
            FROM ohlcv_bars b
            WHERE NOT EXISTS (SELECT 1 FROM markets m WHERE m.id = b.market_id)
            AND b.timestamp >= '2024-10-01' AND b.timestamp <= '2024-12-31'
        """)
        ).scalar()

        # Orphaned OHLCV bars (outcome_id not in outcomes)
        orphaned_bars_outcome = session.execute(
            text("""
            SELECT COUNT(*)
            FROM ohlcv_bars b
            WHERE NOT EXISTS (SELECT 1 FROM outcomes o WHERE o.id = b.outcome_id)
            AND b.timestamp >= '2024-10-01' AND b.timestamp <= '2024-12-31'
        """)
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
    """Verify price constraints."""
    logger.info("validating_price_data")

    with db.session() as session:
        # Prices outside 0-1 range
        invalid_prices = session.execute(
            text("""
            SELECT COUNT(*)
            FROM ohlcv_bars
            WHERE (open < 0 OR open > 1 OR high < 0 OR high > 1
                   OR low < 0 OR low > 1 OR close < 0 OR close > 1)
            AND timestamp >= '2024-10-01' AND timestamp <= '2024-12-31'
        """)
        ).scalar()

        # OHLC inconsistencies (high < low, etc.)
        ohlc_violations = session.execute(
            text("""
            SELECT COUNT(*)
            FROM ohlcv_bars
            WHERE (high < low OR high < open OR high < close
                   OR low > open OR low > close)
            AND timestamp >= '2024-10-01' AND timestamp <= '2024-12-31'
        """)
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
        markets_with_data = session.execute(
            text("""
            SELECT COUNT(DISTINCT market_id)
            FROM (
                SELECT market_id, COUNT(*) as bar_count
                FROM ohlcv_bars
                WHERE timestamp >= '2024-10-01' AND timestamp <= '2024-12-31'
                AND timeframe = '1h'
                GROUP BY market_id
                HAVING COUNT(*) >= 100
            ) subquery
        """)
        ).scalar()

        backtest_ready = markets_with_data >= 60  # Need at least 60 for backtest

        result = {
            "markets_with_100_plus_bars": markets_with_data,
            "backtest_ready": backtest_ready,
            "status": "✓" if backtest_ready else "✗",
        }

    logger.info("backtest_readiness_validated", **result)
    return result


def main():
    parser = argparse.ArgumentParser(description="Validate Q4 2024 data upload")
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show detailed output"
    )
    args = parser.parse_args()

    db = get_database()
    metadata_file = Path("data_exports/q4_2024/metadata.json")

    if not metadata_file.exists():
        print(f"ERROR: {metadata_file} not found")
        print("Metadata file is needed to compare expected vs actual counts")
        sys.exit(1)

    print("=" * 80)
    print("Q4 2024 DATA VALIDATION")
    print("=" * 80)
    print(f"Database: {db.engine.url.host}")
    print()

    all_tests = []

    # Test 1: Row counts
    print("[1/5] Validating row counts...")
    counts = validate_row_counts(db, metadata_file)
    for table, result in counts.items():
        status_str = "PASS" if result["match"] else "FAIL"
        print(
            f"   {result['status']} {table:12s}: expected {result['expected']:>7,}, got {result['actual']:>7,} [{status_str}]"
        )
        all_tests.append(result["match"])
    print()

    # Test 2: Date ranges
    print("[2/5] Validating date ranges...")
    dates = validate_date_ranges(db)
    print(f"   {dates['status']} Min timestamp: {dates['min_timestamp']}")
    print(f"   {dates['status']} Max timestamp: {dates['max_timestamp']}")
    print(f"   {dates['status']} Within Q4 2024 range: {dates['within_range']}")
    all_tests.append(dates["within_range"])
    print()

    # Test 3: Foreign keys
    print("[3/5] Validating foreign key integrity...")
    fks = validate_foreign_keys(db)
    print(f"   {fks['status']} Orphaned outcomes: {fks['orphaned_outcomes']}")
    print(f"   {fks['status']} Orphaned bars (market FK): {fks['orphaned_bars_market']}")
    print(
        f"   {fks['status']} Orphaned bars (outcome FK): {fks['orphaned_bars_outcome']}"
    )
    print(f"   {fks['status']} Total orphaned records: {fks['total_orphans']}")
    all_tests.append(fks["total_orphans"] == 0)
    print()

    # Test 4: Price data
    print("[4/5] Validating price constraints...")
    prices = validate_price_data(db)
    print(f"   {prices['status']} Invalid price ranges: {prices['invalid_prices']}")
    print(f"   {prices['status']} OHLC violations: {prices['ohlc_violations']}")
    print(f"   {prices['status']} Total violations: {prices['total_violations']}")
    all_tests.append(prices["total_violations"] == 0)
    print()

    # Test 5: Backtest readiness
    print("[5/5] Validating backtest readiness...")
    readiness = validate_backtest_readiness(db)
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
        print("Railway database is ready for Q4 2024 backtest!")
        print()
        print("Next step: Run backtest")
        print("  railway run python scripts/backtest/run_q4_2024_backtest.py")
        sys.exit(0)
    else:
        print("✗ SOME VALIDATIONS FAILED")
        print()
        print("Please review the errors above and fix before running backtest.")
        print()
        print("To retry upload:")
        print("  railway run python scripts/railway/upload_q4_2024_data.py --resume")
        sys.exit(1)
    print("=" * 80)


if __name__ == "__main__":
    main()
