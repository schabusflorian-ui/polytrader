#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("MIGRATION 080 AND KELLY TABLE VERIFICATION")
print("=" * 80)
print()

with db.session() as session:
    # 1. Check migration 080 status
    result = session.execute(text("""
        SELECT filename, status, applied_at
        FROM _migrations
        WHERE filename IN ('066_add_kelly_bet_sizing_history.sql', '080_ensure_kelly_bet_sizing_history.sql')
        ORDER BY filename
    """))
    migrations = result.fetchall()

    print("Migration Status:")
    for mig in migrations:
        print(f"  {mig.filename}: {mig.status} (applied: {mig.applied_at})")
    print()

    # 2. Check if table exists
    result = session.execute(text("""
        SELECT EXISTS (
            SELECT FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_name = 'kelly_bet_sizing_history'
        )
    """))
    table_exists = result.scalar()

    if table_exists:
        print("✓ Table kelly_bet_sizing_history EXISTS")

        # Get column count
        result = session.execute(text("""
            SELECT count(*) as column_count
            FROM information_schema.columns
            WHERE table_schema = 'public'
            AND table_name = 'kelly_bet_sizing_history'
        """))
        col_count = result.scalar()
        print(f"✓ Table has {col_count} columns")

        # Get index count
        result = session.execute(text("""
            SELECT count(*) as index_count
            FROM pg_indexes
            WHERE tablename = 'kelly_bet_sizing_history'
        """))
        idx_count = result.scalar()
        print(f"✓ Table has {idx_count} indexes")

        # Get row count
        result = session.execute(text("""
            SELECT count(*) FROM kelly_bet_sizing_history
        """))
        row_count = result.scalar()
        print(f"✓ Table has {row_count} rows")
    else:
        print("✗ Table kelly_bet_sizing_history MISSING")

    print()
    print("=" * 80)
