#!/usr/bin/env python3
"""
Verify Railway Database Migrations

This script checks that all database migrations have been applied
correctly on the Railway PostgreSQL database.

Usage:
    # Using DATABASE_URL environment variable
    DATABASE_URL=postgres://... python scripts/railway/verify_migrations.py
    
    # Or pass URL directly
    python scripts/railway/verify_migrations.py --database-url postgres://...
"""

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))


# Expected critical tables that must exist
CRITICAL_TABLES = [
    # Core trading tables
    "markets",
    "outcomes",
    "accounts",
    "orders",
    "positions",
    "trades",
    
    # Data tables
    "ohlcv_bars",
    "orderbook_snapshots",
    
    # Signal tables
    "unified_signals",
    "strategy_state",
    
    # Factor/analytics tables
    "factor_metrics",
    "trader_profiles",
    "whale_position_snapshots",
    
    # Internal tables
    "_migrations",
]


def verify_migrations(database_url: str) -> bool:
    """Verify database migrations are applied.
    
    Args:
        database_url: PostgreSQL connection URL.
    
    Returns:
        True if all verifications pass.
    """
    try:
        import psycopg2
    except ImportError:
        print("Error: psycopg2 package required. Install with: pip install psycopg2-binary")
        sys.exit(1)
    
    print(f"\n{'='*60}")
    print("Railway Database Migration Verification")
    print(f"Started: {datetime.now(timezone.utc).isoformat()}Z")
    print(f"{'='*60}\n")
    
    # Convert Railway URL format if needed
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    
    try:
        conn = psycopg2.connect(database_url)
        conn.autocommit = True
        cursor = conn.cursor()
        print("✓ Database connection successful\n")
    except Exception as e:
        print(f"✗ Database connection failed: {e}\n")
        return False
    
    passed = 0
    failed = 0
    
    # Check migrations table exists
    print("Checking migrations table...")
    cursor.execute("""
        SELECT EXISTS (
            SELECT FROM information_schema.tables 
            WHERE table_schema = 'public' 
            AND table_name = '_migrations'
        )
    """)
    
    if cursor.fetchone()[0]:
        print("✓ _migrations table exists")
        
        # Get migration counts
        cursor.execute("""
            SELECT status, COUNT(*) 
            FROM _migrations 
            GROUP BY status
        """)
        
        status_counts = dict(cursor.fetchall())
        print(f"  Applied: {status_counts.get('applied', 0)}")
        print(f"  Skipped: {status_counts.get('skipped', 0)}")
        print(f"  Failed: {status_counts.get('failed', 0)}")
        
        # Check for failed migrations
        if status_counts.get('failed', 0) > 0:
            print("\n✗ WARNING: Some migrations failed!")
            cursor.execute("""
                SELECT filename, error_message 
                FROM _migrations 
                WHERE status = 'failed'
                LIMIT 5
            """)
            for row in cursor.fetchall():
                print(f"  - {row[0]}: {row[1][:100] if row[1] else 'No error message'}")
            failed += 1
        else:
            passed += 1
        
        # Get recent migrations
        print("\nRecent migrations:")
        cursor.execute("""
            SELECT filename, status, applied_at 
            FROM _migrations 
            ORDER BY applied_at DESC 
            LIMIT 5
        """)
        for row in cursor.fetchall():
            print(f"  {row[2]}: {row[0]} ({row[1]})")
    else:
        print("✗ _migrations table not found - migrations may not have run")
        failed += 1
    
    # Check critical tables exist
    print(f"\nChecking {len(CRITICAL_TABLES)} critical tables...")
    cursor.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public'
    """)
    
    existing_tables = {row[0] for row in cursor.fetchall()}
    
    missing_tables = []
    for table in CRITICAL_TABLES:
        if table in existing_tables:
            pass  # Don't print each one
        else:
            missing_tables.append(table)
    
    if missing_tables:
        print(f"✗ Missing {len(missing_tables)} critical tables:")
        for table in missing_tables:
            print(f"  - {table}")
        failed += len(missing_tables)
    else:
        print(f"✓ All {len(CRITICAL_TABLES)} critical tables exist")
        passed += 1
    
    # Check total table count
    print(f"\nTotal tables in database: {len(existing_tables)}")
    
    # Check for data in key tables
    print("\nChecking for data in key tables...")
    
    data_checks = [
        ("markets", "Active markets"),
        ("strategies", "Registered strategies"),
        ("accounts", "Trading accounts"),
    ]
    
    for table, description in data_checks:
        if table in existing_tables:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            if count > 0:
                print(f"✓ {description}: {count} rows")
            else:
                print(f"⚠ {description}: 0 rows (may be normal for fresh deployment)")
        else:
            print(f"⚠ {description}: table not found")
    
    # Check for PostgreSQL extensions
    print("\nChecking PostgreSQL extensions...")
    cursor.execute("""
        SELECT extname, extversion 
        FROM pg_extension 
        WHERE extname IN ('uuid-ossp', 'pg_stat_statements', 'timescaledb')
    """)
    
    extensions = cursor.fetchall()
    if extensions:
        for ext in extensions:
            print(f"  {ext[0]} v{ext[1]}")
    else:
        print("  No relevant extensions found (normal for Railway PostgreSQL)")
    
    cursor.close()
    conn.close()
    
    # Summary
    print(f"\n{'='*60}")
    print(f"Verification Summary: {passed} passed, {failed} failed")
    print(f"{'='*60}\n")
    
    if failed == 0:
        print("✓ Database migrations verified successfully!")
        return True
    else:
        print(f"✗ {failed} issue(s) found - review above")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Verify Railway database migrations",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--database-url",
        help="PostgreSQL connection URL (or set DATABASE_URL env var)",
    )
    
    args = parser.parse_args()
    
    database_url = args.database_url or os.environ.get("DATABASE_URL")
    
    if not database_url:
        print("Error: DATABASE_URL not provided")
        print("Usage: DATABASE_URL=postgres://... python verify_migrations.py")
        print("   or: python verify_migrations.py --database-url postgres://...")
        sys.exit(1)
    
    success = verify_migrations(database_url)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
