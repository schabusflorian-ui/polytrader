#!/usr/bin/env python3
"""
Fix PostgreSQL sequences after data restore.

When data is restored/imported to a new database, the auto-increment sequences
may be out of sync with the actual max IDs in the tables. This causes
"duplicate key violates unique constraint" errors.

Run this after any database restore or migration:
    railway run python scripts/railway/fix_sequences.py

Or locally:
    python scripts/railway/fix_sequences.py
"""

import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from sqlalchemy import text

from polytrader.data.storage.database import get_database


# All tables with auto-increment integer IDs
TABLES_WITH_SEQUENCES = [
    "ohlcv_bars",
    "orderbook_snapshots",
    "positions",
    "signals",
    "strategy_results",
    "strategy_executions",
    "kelly_bet_sizing_history",
    "kelly_correlation_cache",
    "factor_weight_history",
    "recalibration_events",
    "alerts",
    "strategy_state",
    "account_transactions",
    "market_metrics",
    "strategy_market_affinity",
]


def fix_sequences():
    """Fix all sequences to be in sync with max IDs."""
    db = get_database()

    print("=" * 60)
    print("POSTGRESQL SEQUENCE FIX")
    print("=" * 60)
    print()

    fixed_count = 0
    skipped_count = 0
    error_count = 0

    with db.get_session() as session:
        for table_name in TABLES_WITH_SEQUENCES:
            try:
                # Check if table exists
                check_query = text("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_schema = 'public'
                        AND table_name = :table_name
                    )
                """)
                result = session.execute(check_query, {"table_name": table_name})
                exists = result.scalar()

                if not exists:
                    print(f"  SKIP: {table_name} (table does not exist)")
                    skipped_count += 1
                    continue

                # Get current max ID
                max_query = text(f"SELECT COALESCE(MAX(id), 0) FROM {table_name}")
                result = session.execute(max_query)
                max_id = result.scalar()

                # Get sequence name
                seq_query = text(f"SELECT pg_get_serial_sequence(:table_name, 'id')")
                result = session.execute(seq_query, {"table_name": table_name})
                seq_name = result.scalar()

                if not seq_name:
                    print(f"  SKIP: {table_name} (no sequence found)")
                    skipped_count += 1
                    continue

                # Get current sequence value
                current_query = text(f"SELECT last_value FROM {seq_name}")
                result = session.execute(current_query)
                current_val = result.scalar()

                # Fix sequence if needed
                if current_val < max_id:
                    new_val = max_id + 1
                    fix_query = text(f"SELECT setval(:seq_name, :new_val, false)")
                    session.execute(fix_query, {"seq_name": seq_name, "new_val": new_val})
                    session.commit()
                    print(f"  FIXED: {table_name}")
                    print(f"         max_id={max_id}, was={current_val}, now={new_val}")
                    fixed_count += 1
                else:
                    print(f"  OK:    {table_name} (max_id={max_id}, seq={current_val})")

            except Exception as e:
                print(f"  ERROR: {table_name} - {e}")
                error_count += 1
                session.rollback()

    print()
    print("=" * 60)
    print(f"SUMMARY: {fixed_count} fixed, {skipped_count} skipped, {error_count} errors")
    print("=" * 60)

    return error_count == 0


def main():
    print("\nChecking database connection...")
    try:
        db = get_database(verify=True)
        print(f"Connected: {db.get_pool_status()}\n")
    except Exception as e:
        print(f"ERROR: Could not connect to database: {e}")
        sys.exit(1)

    success = fix_sequences()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()