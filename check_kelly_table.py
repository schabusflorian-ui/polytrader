#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("KELLY BET SIZING TABLE CHECK")
print("=" * 80)
print()

with db.session() as session:
    # 1. Check if table exists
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
    else:
        print("✗ Table kelly_bet_sizing_history MISSING")
    
    print()
    
    # 2. Check migration status
    result = session.execute(text("""
        SELECT filename, status, applied_at
        FROM _migrations
        WHERE filename = '066_add_kelly_bet_sizing_history.sql'
    """))
    migration = result.fetchone()
    
    if migration:
        print(f"Migration 066 status: {migration.status}")
        print(f"Applied at: {migration.applied_at}")
    else:
        print("Migration 066 NOT FOUND in _migrations table")
    
    print()
    
    # 3. If table exists, check structure
    if table_exists:
        result = session.execute(text("""
            SELECT count(*) as column_count
            FROM information_schema.columns
            WHERE table_schema = 'public'
            AND table_name = 'kelly_bet_sizing_history'
        """))
        col_count = result.scalar()
        print(f"✓ Table has {col_count} columns")
        
        result = session.execute(text("""
            SELECT count(*) as index_count
            FROM pg_indexes
            WHERE tablename = 'kelly_bet_sizing_history'
        """))
        idx_count = result.scalar()
        print(f"✓ Table has {idx_count} indexes")
    
    print()
    print("=" * 80)
