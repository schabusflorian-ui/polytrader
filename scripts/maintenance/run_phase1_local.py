#!/usr/bin/env python3
"""
Phase 1: Database Cleanup - Standalone Script

Run this locally to execute Phase 1 database optimizations:
1. Kill idle-in-transaction connections
2. Run VACUUM ANALYZE
3. Report metrics

Usage:
    python scripts/maintenance/run_phase1_local.py
"""

import os
import subprocess
import sys
from typing import Optional

try:
    import psycopg2
    from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
except ImportError:
    print("❌ Error: psycopg2 not installed")
    print("Install it with: pip install psycopg2-binary")
    sys.exit(1)


def get_database_url() -> str:
    """Get DATABASE_URL from environment or Railway."""
    # Try environment variable first
    database_url = os.environ.get('DATABASE_URL')
    if database_url:
        return database_url

    # Try to get from Railway
    print("DATABASE_URL not in environment, fetching from Railway...")
    try:
        result = subprocess.run(
            ['railway', 'variables', '--json'],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            import json
            variables = json.loads(result.stdout)
            database_url = variables.get('DATABASE_URL')
            if database_url:
                print(f"✓ Got DATABASE_URL from Railway")
                return database_url
    except Exception as e:
        print(f"Could not get DATABASE_URL from Railway: {e}")

    # Last resort: ask user
    print("\n❌ Could not find DATABASE_URL")
    print("\nOptions:")
    print("1. Export DATABASE_URL: export DATABASE_URL='postgres://...'")
    print("2. Get it from Railway dashboard: railway variables")
    print("3. Pass it when running: DATABASE_URL='postgres://...' python scripts/maintenance/run_phase1_local.py")
    sys.exit(1)


def execute_query(cursor, sql: str, description: str, fetch: bool = True):
    """Execute SQL and print results."""
    print(f"\n{'='*70}")
    print(f"{description}")
    print(f"{'='*70}")

    try:
        cursor.execute(sql)

        if fetch and cursor.description:
            rows = cursor.fetchall()
            if rows:
                # Print column names
                columns = [desc[0] for desc in cursor.description]
                print(" | ".join(columns))
                print("-" * 70)

                # Print rows
                for row in rows:
                    print(" | ".join(str(v) for v in row))
                print(f"\n{len(rows)} row(s)")
            else:
                print("(No rows returned)")
        else:
            print("✓ Command completed")

    except Exception as e:
        print(f"❌ Error: {e}")
        raise


def main():
    """Run Phase 1 cleanup."""
    print("\n" + "="*70)
    print("PHASE 1: DATABASE CLEANUP - STARTING")
    print("="*70)

    # Get database URL
    database_url = get_database_url()

    # Connect to database
    print("\nConnecting to database...")
    try:
        conn = psycopg2.connect(database_url)
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        cursor = conn.cursor()
        print("✓ Connected to database")
    except Exception as e:
        print(f"❌ Failed to connect: {e}")
        sys.exit(1)

    try:
        # STEP 1: Check idle-in-transaction connections BEFORE
        execute_query(cursor, """
            SELECT
                pid,
                usename,
                application_name,
                state,
                NOW() - state_change AS duration,
                LEFT(query, 80) AS query
            FROM pg_stat_activity
            WHERE state = 'idle in transaction'
            ORDER BY state_change ASC;
        """, "Step 1a: Idle-in-Transaction Connections (BEFORE cleanup)")

        # STEP 2: Kill idle-in-transaction connections > 5 minutes
        execute_query(cursor, """
            SELECT
                pg_terminate_backend(pid) AS terminated,
                pid,
                usename,
                NOW() - state_change AS duration
            FROM pg_stat_activity
            WHERE state = 'idle in transaction'
            AND NOW() - state_change > INTERVAL '5 minutes';
        """, "Step 1b: Killing Long-Running Idle Transactions (>5 min)")

        # STEP 3: Check dead rows BEFORE VACUUM
        execute_query(cursor, """
            SELECT
                relname AS table_name,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows,
                ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct
            FROM pg_stat_user_tables
            WHERE n_dead_tup > 1000
            ORDER BY n_dead_tup DESC
            LIMIT 10;
        """, "Step 2: Dead Rows (BEFORE VACUUM)")

        # STEP 4: Run VACUUM ANALYZE on key tables
        print("\n" + "="*70)
        print("Step 3: Running VACUUM ANALYZE on Key Tables")
        print("="*70)

        tables = ['orderbook_snapshots', 'ohlcv_bars', 'strategy_results', 'flow_metrics']
        for table in tables:
            print(f"\n  VACUUMing {table}...", end=" ", flush=True)
            try:
                cursor.execute(f"VACUUM ANALYZE {table};")
                print("✓ Complete")
            except Exception as e:
                print(f"❌ Error: {e}")

        # STEP 5: Check dead rows AFTER VACUUM
        execute_query(cursor, """
            SELECT
                relname AS table_name,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows,
                ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct
            FROM pg_stat_user_tables
            WHERE n_live_tup > 0
            ORDER BY n_dead_tup DESC
            LIMIT 10;
        """, "Step 4: Dead Rows (AFTER VACUUM)")

        # STEP 6: Cache hit rate
        execute_query(cursor, """
            SELECT
                ROUND(100.0 * SUM(heap_blks_hit) /
                      NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2) AS cache_hit_rate_pct,
                pg_size_pretty(SUM(heap_blks_hit) * 8192) AS data_from_cache,
                pg_size_pretty(SUM(heap_blks_read) * 8192) AS data_from_disk
            FROM pg_statio_user_tables;
        """, "Step 5: Cache Hit Rate")

        # STEP 7: Connection pool status
        execute_query(cursor, """
            SELECT
                state,
                COUNT(*) AS connections
            FROM pg_stat_activity
            GROUP BY state
            ORDER BY COUNT(*) DESC;
        """, "Step 6: Connection Pool Status")

        # STEP 8: Idle-in-transaction AFTER
        execute_query(cursor, """
            SELECT
                COUNT(*) AS idle_in_transaction_count
            FROM pg_stat_activity
            WHERE state = 'idle in transaction';
        """, "Step 7: Idle-in-Transaction Count (AFTER cleanup)")

        print("\n" + "="*70)
        print("✅ PHASE 1: DATABASE CLEANUP - COMPLETE")
        print("="*70)
        print("\nNext steps:")
        print("1. Review the metrics above")
        print("2. Run health check: python scripts/maintenance/verify_health_local.py")
        print("3. If results look good, run Phase 2: python scripts/maintenance/run_phase2_local.py")

    except Exception as e:
        print(f"\n❌ Phase 1 failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
