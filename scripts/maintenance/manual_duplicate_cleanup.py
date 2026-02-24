#!/usr/bin/env python3
"""Manual duplicate cleanup if migration 081 failed."""
import sys
import argparse
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

# Parse arguments
parser = argparse.ArgumentParser(description='Clean up duplicate correlations')
parser.add_argument('--yes', '-y', action='store_true', help='Skip confirmation prompt')
args = parser.parse_args()

db = get_database()

print("=" * 80)
print("MANUAL DUPLICATE CLEANUP")
print("=" * 80)
print()

with db.session() as session:
    # Step 1: Check current duplicate count
    result = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
            FROM portfolio_correlations
            GROUP BY position_id_1, position_id_2, lookback_hours
            HAVING COUNT(*) > 1
        ) dups
    """))

    dup_count = result.scalar()

    if dup_count == 0:
        print("✓ No duplicates to clean up!")
        print()
        print("=" * 80)
        sys.exit(0)

    print(f"Found {dup_count:,} duplicate tuples")
    print()

    # Step 2: Show sample duplicates
    result = session.execute(text("""
        SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
        FROM portfolio_correlations
        GROUP BY position_id_1, position_id_2, lookback_hours
        HAVING COUNT(*) > 1
        LIMIT 5
    """))

    print("Sample duplicates:")
    for row in result:
        print(f"  {row.position_id_1[:16]}... <-> {row.position_id_2[:16]}... (lookback={row.lookback_hours}h): {row.cnt} copies")

    print()

    # Step 3: Confirm cleanup
    print(f"About to delete ~{dup_count:,} duplicate rows (keeping newest per tuple)")

    if not args.yes:
        try:
            response = input("Continue? (yes/no): ")
            if response.lower() != 'yes':
                print("Aborted.")
                sys.exit(1)
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.")
            sys.exit(1)
    else:
        print("Auto-confirmed with --yes flag")

    # Step 4: Clean up duplicates (keep newest)
    print("\nCleaning up...")
    result = session.execute(text("""
        WITH duplicates AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY position_id_1, position_id_2, lookback_hours
                       ORDER BY calculation_timestamp DESC
                   ) as rn
            FROM portfolio_correlations
        )
        DELETE FROM portfolio_correlations
        WHERE id IN (SELECT id FROM duplicates WHERE rn > 1)
    """))

    deleted = result.rowcount
    session.commit()

    print(f"✓ Deleted {deleted:,} duplicate rows")
    print()

    # Step 5: Verify cleanup
    result = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
            FROM portfolio_correlations
            GROUP BY position_id_1, position_id_2, lookback_hours
            HAVING COUNT(*) > 1
        ) dups
    """))

    remaining = result.scalar()

    if remaining == 0:
        print("✓ Cleanup complete! No duplicates remaining.")
    else:
        print(f"⚠️  Warning: {remaining} duplicate tuples still remain")
        print("   May need to investigate constraint issues")

    print()
    print("=" * 80)
