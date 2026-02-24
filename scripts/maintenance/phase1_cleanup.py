#!/usr/bin/env python3
"""
Phase 1: Database Cleanup Script

Executes Phase 1 database optimizations:
1. Kill idle-in-transaction connections older than 5 minutes
2. Run VACUUM ANALYZE on key tables
3. Report metrics

Usage:
    railway run python scripts/maintenance/phase1_cleanup.py
"""

import sys
from pathlib import Path

# Add project root
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text
from polytrader.data.storage.database import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def execute_sql(conn, sql, description):
    """Execute SQL and print results."""
    logger.info(f"executing_{description.lower().replace(' ', '_')}", sql=sql[:100])
    print(f"\n{'='*70}")
    print(f"{description}")
    print(f"{'='*70}")

    try:
        result = conn.execute(text(sql))
        if result.returns_rows:
            rows = result.fetchall()
            if rows:
                # Print column names
                if result.keys():
                    print(" | ".join(str(k) for k in result.keys()))
                    print("-" * 70)
                # Print rows
                for row in rows:
                    print(" | ".join(str(v) for v in row))
                print(f"\n{len(rows)} rows")
            else:
                print("(No rows returned)")
        else:
            print(f"✓ Command completed successfully")
    except Exception as e:
        logger.error(f"sql_failed", description=description, error=str(e))
        print(f"❌ Error: {e}")


def main():
    """Run Phase 1 cleanup."""
    print("\n" + "="*70)
    print("PHASE 1: DATABASE CLEANUP - STARTING")
    print("="*70)

    db = get_database()

    with db.engine.begin() as conn:
        # STEP 1: Check idle-in-transaction connections
        execute_sql(conn, """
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
        """, "Step 1a: Idle-in-Transaction Connections (before cleanup)")

        # STEP 2: Kill idle-in-transaction connections > 5 minutes
        execute_sql(conn, """
            SELECT
                pg_terminate_backend(pid) AS terminated,
                pid,
                usename,
                NOW() - state_change AS duration
            FROM pg_stat_activity
            WHERE state = 'idle in transaction'
            AND NOW() - state_change > INTERVAL '5 minutes';
        """, "Step 1b: Killing Long-Running Idle Transactions")

        # STEP 3: Check dead rows BEFORE VACUUM
        execute_sql(conn, """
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

        # STEP 4: Run VACUUM ANALYZE
        print("\n" + "="*70)
        print("Step 3: Running VACUUM ANALYZE on Key Tables")
        print("="*70)

        tables = ['orderbook_snapshots', 'ohlcv_bars', 'strategy_results', 'flow_metrics']
        for table in tables:
            print(f"\nVACUUMing {table}...")
            try:
                conn.execute(text(f"VACUUM ANALYZE {table};"))
                conn.commit()
                print(f"  ✓ {table} - Complete")
            except Exception as e:
                print(f"  ❌ {table} - Error: {e}")

        # STEP 5: Check dead rows AFTER VACUUM
        execute_sql(conn, """
            SELECT
                relname AS table_name,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows,
                ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct
            FROM pg_stat_user_tables
            WHERE n_dead_tup > 100
            ORDER BY n_dead_tup DESC
            LIMIT 10;
        """, "Step 4: Dead Rows (AFTER VACUUM)")

        # STEP 6: Cache hit rate
        execute_sql(conn, """
            SELECT
                ROUND(100.0 * SUM(heap_blks_hit) /
                      NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2) AS cache_hit_rate_pct,
                pg_size_pretty(SUM(heap_blks_hit) * 8192) AS data_from_cache,
                pg_size_pretty(SUM(heap_blks_read) * 8192) AS data_from_disk
            FROM pg_statio_user_tables;
        """, "Step 5: Cache Hit Rate")

        # STEP 7: Connection pool status
        execute_sql(conn, """
            SELECT
                state,
                COUNT(*) AS connections
            FROM pg_stat_activity
            GROUP BY state
            ORDER BY COUNT(*) DESC;
        """, "Step 6: Connection Pool Status")

    print("\n" + "="*70)
    print("✅ PHASE 1: DATABASE CLEANUP - COMPLETE")
    print("="*70)
    print("\nNext steps:")
    print("1. Review the metrics above")
    print("2. Run: railway run python scripts/maintenance/verify_health.py")
    print("3. If results look good, proceed with Phase 2")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error("phase1_failed", error=str(e), exc_info=True)
        print(f"\n❌ Phase 1 failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
