#!/usr/bin/env python3
"""
Measure Redis cache impact quantitatively.

Shows:
1. What's currently cached
2. Cache hit/miss rates
3. API call reduction
4. Postgres query patterns
5. Cost savings estimate
"""

import os
import sys
from pathlib import Path
import time

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sqlalchemy import text
from polytrader.core.config import get_settings
from polytrader.core.cache import get_cache, is_redis_cache
from polytrader.data.storage import get_database


def measure_cache_stats():
    """Get current cache statistics."""
    print("=" * 60)
    print("REDIS CACHE IMPACT ANALYSIS")
    print("=" * 60)
    print()

    cache = get_cache()

    if not is_redis_cache():
        print("❌ Redis not enabled! Using in-memory cache.")
        print("   Set CACHE_TYPE=redis to enable Redis caching.")
        return

    # Get Redis stats
    redis_client = cache._redis
    info = redis_client.info()

    # Calculate metrics
    total_commands = info.get('total_commands_processed', 0)
    hits = info.get('keyspace_hits', 0)
    misses = info.get('keyspace_misses', 0)
    total_lookups = hits + misses
    hit_rate = (hits / total_lookups * 100) if total_lookups > 0 else 0

    print("📊 CACHE STATISTICS")
    print("-" * 60)
    print(f"  Redis version: {info.get('redis_version')}")
    print(f"  Uptime: {info.get('uptime_in_days', 0)} days")
    print(f"  Connected clients: {info.get('connected_clients')}")
    print(f"  Total commands processed: {total_commands:,}")
    print()
    print(f"  Cache lookups: {total_lookups:,}")
    print(f"  Cache hits: {hits:,} ({hit_rate:.1f}%)")
    print(f"  Cache misses: {misses:,} ({100-hit_rate:.1f}%)")
    print(f"  Memory used: {info.get('used_memory_human')}")
    print()

    # Analyze what's cached
    keys = redis_client.keys("*")
    key_prefixes = {}
    for key in keys:
        key_str = key.decode() if isinstance(key, bytes) else key
        prefix = key_str.split(":")[0] if ":" in key_str else "other"
        key_prefixes[prefix] = key_prefixes.get(prefix, 0) + 1

    print("📦 CACHED DATA BY TYPE")
    print("-" * 60)
    total_keys = len(keys)
    for prefix, count in sorted(key_prefixes.items(), key=lambda x: x[1], reverse=True):
        pct = count / total_keys * 100 if total_keys > 0 else 0
        print(f"  {prefix:30s}: {count:5d} keys ({pct:5.1f}%)")
    print(f"  {'TOTAL':30s}: {total_keys:5d} keys")
    print()

    # Calculate API call savings
    # Assumption: Each cache hit = 1 saved API call (~100ms + rate limit slot)
    saved_api_calls = hits
    estimated_time_saved_sec = saved_api_calls * 0.1  # 100ms per API call

    print("💰 COST SAVINGS ESTIMATE")
    print("-" * 60)
    print(f"  API calls avoided: {saved_api_calls:,}")
    print(f"  Time saved: {estimated_time_saved_sec:.1f}s ({estimated_time_saved_sec/3600:.2f} hours)")
    print(f"  Rate limit slots saved: {saved_api_calls:,}")
    print()

    # Check what's NOT being cached from database
    db = get_database()

    print("🗄️  DATABASE QUERY ANALYSIS")
    print("-" * 60)

    with db.engine.connect() as conn:
        # Check recent queries (if pg_stat_statements enabled)
        try:
            result = conn.execute(text("""
                SELECT COUNT(*) as count FROM pg_stat_statements LIMIT 1
            """))
            result.fetchone()

            # Get most frequent queries
            result = conn.execute(text("""
                SELECT
                    substring(query, 1, 60) as query_short,
                    calls,
                    total_exec_time::numeric(10,2) as total_ms,
                    mean_exec_time::numeric(10,2) as mean_ms
                FROM pg_stat_statements
                WHERE query NOT LIKE '%pg_stat_statements%'
                  AND query NOT LIKE '%pg_catalog%'
                ORDER BY calls DESC
                LIMIT 10
            """))

            print("  Top 10 most frequent queries:")
            for row in result:
                print(f"    {row[1]:6,} calls | {row[3]:7.2f}ms avg | {row[0]}")
            print()
        except Exception:
            print("  ⚠️  pg_stat_statements not enabled (can't analyze query patterns)")
            print()

        # Check table sizes
        result = conn.execute(text("""
            SELECT
                schemaname,
                tablename,
                pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size,
                pg_total_relation_size(schemaname||'.'||tablename) as size_bytes
            FROM pg_tables
            WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
            ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
            LIMIT 10
        """))

        print("  Largest tables (potential cache targets):")
        for row in result:
            print(f"    {row[1]:30s}: {row[2]:>10s}")
        print()

    # Recommendations
    print("💡 OPTIMIZATION RECOMMENDATIONS")
    print("-" * 60)

    if hit_rate < 50:
        print("  ⚠️  Low cache hit rate (<50%)")
        print("     → Add more data to cache")
        print("     → Increase TTLs for stable data")
    elif hit_rate > 80:
        print("  ✅ Excellent cache hit rate (>80%)")

    if 'gamma' in key_prefixes and key_prefixes['gamma'] > 100:
        print("  ✅ API response caching working")
    else:
        print("  ⚠️  Few API responses cached")
        print("     → Verify gamma_client is using cache")

    # Check for database query caching
    db_related = sum(v for k, v in key_prefixes.items()
                    if k in ['intelligence', 'market', 'factor', 'trader'])
    if db_related < 10:
        print("  ⚠️  Limited database query caching")
        print("     → Consider caching:")
        print("        - Market factor scores (read frequently)")
        print("        - Trader profiles (rarely change)")
        print("        - Intelligence reports (computed once)")

    print()
    print("=" * 60)


if __name__ == "__main__":
    try:
        measure_cache_stats()
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)