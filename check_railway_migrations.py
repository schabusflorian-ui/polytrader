#!/usr/bin/env python3
"""Check Railway migration status for 080/081."""
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("RAILWAY MIGRATION STATUS CHECK")
print("=" * 80)
print()

with db.session() as session:
    # Check migrations 080/081
    result = session.execute(text("""
        SELECT filename, status, applied_at
        FROM _migrations
        WHERE filename LIKE '%080%' OR filename LIKE '%081%'
        ORDER BY filename
    """))

    rows = list(result)
    if rows:
        print("Migrations 080/081 found:")
        for row in rows:
            print(f"  {row.filename:60s} {row.status:10s} {str(row.applied_at)[:19]}")
    else:
        print("NO migrations 080/081 found in _migrations table")
    print()

    # Check all correlation-related migrations
    result = session.execute(text("""
        SELECT filename, status, applied_at
        FROM _migrations
        WHERE filename LIKE '%correlation%'
        ORDER BY filename
    """))

    rows = list(result)
    print(f"All correlation-related migrations ({len(rows)}):")
    for row in rows:
        print(f"  {row.filename:60s} {row.status:10s} {str(row.applied_at)[:19]}")
    print()

    # Check constraint status
    result = session.execute(text("""
        SELECT constraint_name, string_agg(column_name, ', ' ORDER BY ordinal_position) as columns
        FROM information_schema.key_column_usage
        WHERE table_name = 'portfolio_correlations'
        AND constraint_name LIKE '%correlation%'
        GROUP BY constraint_name
        ORDER BY constraint_name
    """))

    rows = list(result)
    print(f"Constraints on portfolio_correlations ({len(rows)}):")
    for row in rows:
        print(f"  {row.constraint_name:60s} ({row.columns})")
    print()

    # Check duplicate count
    result = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
            FROM portfolio_correlations
            GROUP BY position_id_1, position_id_2, lookback_hours
            HAVING COUNT(*) > 1
        ) dups
    """))

    dup_count = result.scalar()
    print(f"Duplicate tuples: {dup_count:,}")

    # Check fresh data
    result = session.execute(text("""
        SELECT
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '1 hour') as fresh_1h,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '24 hours') as fresh_24h,
            COUNT(*) as total,
            MAX(calculation_timestamp) as newest
        FROM portfolio_correlations
    """))

    row = result.fetchone()
    print(f"Fresh correlations (1h): {row.fresh_1h:,}")
    print(f"Fresh correlations (24h): {row.fresh_24h:,}")
    print(f"Total correlations: {row.total:,}")
    print(f"Newest: {row.newest}")

print()
print("=" * 80)
