#!/usr/bin/env python3
"""
Verify Database Health - Standalone Script

Run this locally to check database health metrics.

Usage:
    python scripts/maintenance/verify_health_local.py
"""

import os
import subprocess
import sys

try:
    import psycopg2
except ImportError:
    print("❌ Error: psycopg2 not installed")
    print("Install it with: pip install psycopg2-binary")
    sys.exit(1)


def get_database_url() -> str:
    """Get DATABASE_URL from environment or Railway."""
    database_url = os.environ.get('DATABASE_URL')
    if database_url:
        return database_url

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

    print("\n❌ Could not find DATABASE_URL")
    print("Export it with: export DATABASE_URL='postgres://...'")
    sys.exit(1)


def execute_query(cursor, sql: str, description: str):
    """Execute SQL and print results."""
    print(f"\n{'='*70}")
    print(f"{description}")
    print(f"{'='*70}")

    try:
        cursor.execute(sql)
        rows = cursor.fetchall()

        if rows:
            columns = [desc[0] for desc in cursor.description]
            print(" | ".join(columns))
            print("-" * 70)

            for row in rows:
                print(" | ".join(str(v) for v in row))
            print(f"\n{len(rows)} row(s)")
        else:
            print("(No rows returned)")

    except Exception as e:
        print(f"❌ Error: {e}")


def main():
    """Run health check."""
    print("\n" + "="*70)
    print("DATABASE HEALTH CHECK")
    print("="*70)

    database_url = get_database_url()

    print("\nConnecting to database...")
    try:
        conn = psycopg2.connect(database_url)
        cursor = conn.cursor()
        print("✓ Connected")
    except Exception as e:
        print(f"❌ Failed to connect: {e}")
        sys.exit(1)

    try:
        # 1. Cache Hit Rate
        execute_query(cursor, """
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
                    WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 80 THEN '✅ GOOD'
                    WHEN ROUND(100.0 * hit / NULLIF(hit + read, 0), 2) >= 70 THEN '⚠️  FAIR'
                    ELSE '❌ POOR'
                END AS status,
                pg_size_pretty(hit * 8192) AS data_from_cache,
                pg_size_pretty(read * 8192) AS data_from_disk
            FROM cache_stats;
        """, "1. Cache Hit Rate (Target: >90%)")

        # 2. Dead Rows
        execute_query(cursor, """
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
        """, "2. Dead Rows by Table (Target: <10%)")

        # 3. Connection Pool
        execute_query(cursor, """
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

        # 4. Idle-in-Transaction
        execute_query(cursor, """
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

        # 5. Table Sizes
        execute_query(cursor, """
            SELECT
                tablename,
                pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS total_size,
                pg_size_pretty(pg_relation_size(schemaname||'.'||tablename)) AS table_size,
                pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename) -
                              pg_relation_size(schemaname||'.'||tablename)) AS index_size,
                n_live_tup AS live_rows,
                n_dead_tup AS dead_rows
            FROM pg_stat_user_tables
            ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
            LIMIT 10;
        """, "5. Largest Tables")

        print("\n" + "="*70)
        print("✅ HEALTH CHECK COMPLETE")
        print("="*70)

    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
