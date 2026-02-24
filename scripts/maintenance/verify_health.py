#!/usr/bin/env python3
"""
Verify Database Health Script

Checks database health metrics after optimizations.

Usage:
    railway run python scripts/maintenance/verify_health.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text
from polytrader.data.storage.database import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def execute_sql(conn, sql, description):
    """Execute SQL and print results."""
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
    except Exception as e:
        print(f"❌ Error: {e}")


def main():
    """Run health check."""
    print("\n" + "="*70)
    print("DATABASE HEALTH CHECK")
    print("="*70)

    db = get_database()

    with db.engine.begin() as conn:
        # Cache Hit Rate
        execute_sql(conn, """
            WITH cache_stats AS (
                SELECT
                    SUM(heap_blks_hit) AS hit,
                    SUM(heap_blks_read) AS read
                FROM pg_statio_user_tables
            )
            SELECT
                ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) AS cache_hit_rate_pct,
                CASE
                    WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 90 THEN '✅ EXCELLENT'
                    WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 80 THEN '⚠️  GOOD'
                    WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 70 THEN '⚠️  FAIR'
                    ELSE '❌ POOR'
                END AS status,
                pg_size_pretty(hit * 8192) AS data_from_cache,
                pg_size_pretty(read * 8192) AS data_from_disk
            FROM cache_stats;
        """, "1. Cache Hit Rate (Target: >90%)")

        # Dead Rows
        execute_sql(conn, """
            SELECT
                relname AS table_name,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows,
                ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct,
                CASE
                    WHEN ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) < 5 THEN '✅ GOOD'
                    WHEN ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) < 10 THEN '⚠️  FAIR'
                    ELSE '❌ NEEDS VACUUM'
                END AS status
            FROM pg_stat_user_tables
            WHERE n_live_tup > 0
            ORDER BY n_dead_tup DESC
            LIMIT 10;
        """, "2. Dead Rows (Target: <10%)")

        # Connection Pool
        execute_sql(conn, """
            WITH connection_stats AS (
                SELECT
                    COUNT(*) AS total_connections,
                    COUNT(*) FILTER (WHERE state = 'active') AS active,
                    COUNT(*) FILTER (WHERE state = 'idle') AS idle,
                    COUNT(*) FILTER (WHERE state = 'idle in transaction') AS idle_in_transaction,
                    (SELECT setting::int FROM pg_settings WHERE name = 'max_connections') AS max_connections
                FROM pg_stat_activity
            )
            SELECT
                total_connections,
                active,
                idle,
                idle_in_transaction,
                max_connections,
                ROUND(100.0 * total_connections / max_connections, 2) AS utilization_pct,
                CASE
                    WHEN ROUND(100.0 * total_connections / max_connections, 2) < 70 THEN '✅ GOOD'
                    WHEN ROUND(100.0 * total_connections / max_connections, 2) < 85 THEN '⚠️  FAIR'
                    ELSE '❌ CONGESTION'
                END AS status
            FROM connection_stats;
        """, "3. Connection Pool (Target: <70%)")

        # Idle-in-Transaction
        execute_sql(conn, """
            SELECT
                COUNT(*) AS count,
                CASE
                    WHEN COUNT(*) = 0 THEN '✅ EXCELLENT'
                    WHEN COUNT(*) < 3 THEN '⚠️  FAIR'
                    ELSE '❌ BLOCKING VACUUM'
                END AS status
            FROM pg_stat_activity
            WHERE state = 'idle in transaction';
        """, "4. Idle-in-Transaction (Target: 0)")

        # Table Sizes
        execute_sql(conn, """
            SELECT
                tablename,
                pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS total_size,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows
            FROM pg_stat_user_tables
            ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
            LIMIT 10;
        """, "5. Largest Tables")

    print("\n" + "="*70)
    print("✅ HEALTH CHECK COMPLETE")
    print("="*70)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error("health_check_failed", error=str(e), exc_info=True)
        print(f"\n❌ Health check failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
