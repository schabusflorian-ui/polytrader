#!/usr/bin/env python3
"""
Audit what indexes were dropped and analyze safety.
"""
import os, psycopg2
from datetime import datetime, timezone

conn = psycopg2.connect(os.environ['DATABASE_URL'])
c = conn.cursor()

print("="*70)
print("INDEX DROP SAFETY AUDIT")
print("="*70)

# 1. Check statistics age
print("\n1. STATISTICS AGE (critical for determining if 0 scans is accurate):")
c.execute("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
stats_reset = c.fetchone()[0]
if stats_reset:
    age_days = (datetime.now(timezone.utc) - stats_reset).days
    print(f"   Stats reset: {stats_reset}")
    print(f"   Age: {age_days} days")
    if age_days < 7:
        print(f"   ❌ UNSAFE: Stats only {age_days} days old - not enough history!")
        print(f"   Indexes might be used infrequently (weekly/monthly)")
    elif age_days < 30:
        print(f"   ⚠️  CAUTION: Stats {age_days} days old - monthly patterns not captured")
    else:
        print(f"   ✅ SAFE: Stats {age_days} days old - good coverage")
else:
    print("   ❌ UNSAFE: No stats reset timestamp - cannot determine age!")

# 2. Current state
print("\n2. CURRENT INDEX STATE:")
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes")
total_now = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0")
unused_now = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan > 0")
used_now = c.fetchone()[0]
print(f"   Total indexes: {total_now}")
print(f"   Used (scanned): {used_now}")
print(f"   Unused (0 scans): {unused_now}")

# 3. Analyze unused indexes by category
print("\n3. UNUSED INDEXES BY CATEGORY:")

# Primary keys - NEVER DROP
c.execute("""
    SELECT COUNT(*), pg_size_pretty(SUM(pg_relation_size(indexrelid)))
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0 AND indexrelname LIKE '%_pkey'
""")
pkey_count, pkey_size = c.fetchone()
print(f"   Primary Keys (_pkey): {pkey_count or 0} indexes, {pkey_size or '0 bytes'}")
print(f"     ❌ NEVER DROP - database requires these for row identity")

# Unique constraints - NEVER DROP
c.execute("""
    SELECT COUNT(*), pg_size_pretty(SUM(pg_relation_size(indexrelid)))
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0 AND (
        indexrelname LIKE '%_key' OR
        indexrelname LIKE 'uq_%' OR
        indexrelname LIKE '%_unique%'
    )
""")
unique_count, unique_size = c.fetchone()
print(f"   Unique Constraints (*_key, uq_*): {unique_count or 0} indexes, {unique_size or '0 bytes'}")
print(f"     ❌ NEVER DROP - enforce data integrity constraints")

# Foreign key indexes - BE CAREFUL
c.execute("""
    SELECT COUNT(*), pg_size_pretty(SUM(pg_relation_size(indexrelid)))
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0 AND (
        indexrelname LIKE '%_fk' OR
        indexrelname LIKE 'idx_%_id'
    )
""")
fk_count, fk_size = c.fetchone()
print(f"   Foreign Key indexes (*_fk, idx_*_id): {fk_count or 0} indexes, {fk_size or '0 bytes'}")
print(f"     ⚠️  CAUTION - needed for JOIN performance, cascade deletes")

# Regular indexes - SAFE IF TRULY UNUSED
c.execute("""
    SELECT COUNT(*), pg_size_pretty(SUM(pg_relation_size(indexrelid)))
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE '%_pkey'
    AND indexrelname NOT LIKE '%_key'
    AND indexrelname NOT LIKE 'uq_%'
    AND indexrelname NOT LIKE '%_unique%'
    AND indexrelname NOT LIKE '%_fk'
    AND indexrelname NOT LIKE 'idx_%_id'
""")
regular_count, regular_size = c.fetchone()
print(f"   Regular indexes: {regular_count or 0} indexes, {regular_size or '0 bytes'}")
print(f"     ✅ SAFE TO DROP if stats are mature (>30 days)")

# 4. Code usage analysis - check tables we know are actively used
print("\n4. CRITICAL TABLES (actively used in production):")
critical_tables = [
    'markets', 'outcomes', 'orderbook_snapshots', 'ohlcv_bars',
    'signals', 'strategy_results', 'market_context', 'market_flow_metrics',
    'portfolio_correlations', 'market_factor_scores'
]

for table in critical_tables:
    c.execute(f"""
        SELECT
            COUNT(*) FILTER (WHERE idx_scan = 0) as unused,
            COUNT(*) FILTER (WHERE idx_scan > 0) as used,
            COUNT(*) as total
        FROM pg_stat_user_indexes
        WHERE relname = %s
        AND indexrelname NOT LIKE '%%_pkey'
    """, (table,))
    row = c.fetchone()
    if row and row[2] > 0:
        print(f"   {table}: {row[1]} used, {row[0]} unused (of {row[2]} total)")
        if row[0] > 0:
            # Show which indexes are unused
            c.execute(f"""
                SELECT indexrelname, pg_size_pretty(pg_relation_size(indexrelid))
                FROM pg_stat_user_indexes
                WHERE relname = %s
                AND idx_scan = 0
                AND indexrelname NOT LIKE '%%_pkey'
                ORDER BY pg_relation_size(indexrelid) DESC
                LIMIT 3
            """, (table,))
            for idx_row in c.fetchall():
                print(f"     - {idx_row[0]} ({idx_row[1]})")

# 5. Recommendation
print("\n5. SAFETY RECOMMENDATIONS:")
print(f"   ✅ SAFE TO DROP:")
print(f"      - Regular indexes with 0 scans (if stats >30 days old)")
print(f"      - Duplicate indexes (same columns)")
print(f"      - GIN indexes on JSONB columns we no longer query")
print(f"   ")
print(f"   ❌ NEVER DROP:")
print(f"      - Primary keys (*_pkey)")
print(f"      - Unique constraints (*_key, uq_*)")
print(f"      - Foreign key indexes (*_fk, idx_*_id)")
print(f"   ")
print(f"   ⚠️  VERIFY BEFORE DROPPING:")
print(f"      - Indexes on critical production tables")
print(f"      - Indexes created in recent migrations")
print(f"      - Indexes mentioned in CLAUDE.md or docs/")

print("\n" + "="*70)
print("AUDIT COMPLETE")
print("="*70)

c.close()
conn.close()
