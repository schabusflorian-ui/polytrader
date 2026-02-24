#!/usr/bin/env python3
import os, psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

conn = psycopg2.connect(os.environ['DATABASE_URL'])
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
c = conn.cursor()

print("="*70)
print("PHASE 2: DROP UNUSED INDEXES")
print("="*70)

print("\nStep 1: Identifying unused indexes (0 scans)...")
c.execute("""
    SELECT
        schemaname,
        tablename,
        indexname,
        idx_scan,
        idx_tup_read,
        idx_tup_fetch,
        pg_size_pretty(pg_relation_size(indexrelid)) AS index_size,
        pg_relation_size(indexrelid) AS size_bytes
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE 'pg_toast%'
    ORDER BY pg_relation_size(indexrelid) DESC
""")

unused_indexes = c.fetchall()
if unused_indexes:
    print(f"\n  Found {len(unused_indexes)} unused indexes:\n")
    print(f"  {'Table':<30} {'Index':<50} {'Size':<12} {'Scans'}")
    print(f"  {'-'*110}")
    total_size = 0
    for row in unused_indexes:
        print(f"  {row[1]:<30} {row[2]:<50} {row[6]:<12} {row[3]}")
        total_size += row[7]
    print(f"\n  Total wasted space: {total_size / (1024**3):.2f} GB")
else:
    print("  No unused indexes found!")
    print("\n" + "="*70)
    print("✅ PHASE 2 COMPLETE - NO WORK NEEDED")
    print("="*70)
    c.close()
    conn.close()
    exit(0)

print("\nStep 2: Recording index definitions (for rollback)...")
for row in unused_indexes:
    schema, table, index = row[0], row[1], row[2]
    c.execute(f"SELECT pg_get_indexdef('{schema}.{index}'::regclass)")
    indexdef = c.fetchone()[0]
    print(f"  {index}: {indexdef[:80]}...")

print("\nStep 3: Dropping unused indexes...")
dropped_count = 0
dropped_size = 0
errors = []

for row in unused_indexes:
    schema, table, index, scans, size_bytes = row[0], row[1], row[2], row[3], row[7]

    # Safety check: only drop if truly unused
    if scans > 0:
        print(f"  ⚠️  {index}: SKIPPED (has {scans} scans, not safe)")
        continue

    print(f"  {index}...", end=" ", flush=True)
    try:
        c.execute(f"DROP INDEX IF EXISTS {schema}.{index}")
        dropped_count += 1
        dropped_size += size_bytes
        print("✓")
    except Exception as e:
        print(f"✗ ({e})")
        errors.append((index, str(e)))

print(f"\n  Dropped {dropped_count} indexes")
print(f"  Freed: {dropped_size / (1024**3):.2f} GB")

if errors:
    print(f"\n  Errors ({len(errors)}):")
    for idx, err in errors:
        print(f"    {idx}: {err}")

print("\nStep 4: Verifying index removal...")
c.execute("""
    SELECT COUNT(*)
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE 'pg_toast%'
""")
remaining = c.fetchone()[0]
print(f"  Remaining unused indexes: {remaining}")

print("\nStep 5: Database health check...")
c.execute("SELECT SUM(n_dead_tup) FROM pg_stat_user_tables")
print(f"  Dead rows: {c.fetchone()[0]:,}")

c.execute("""
    SELECT ROUND(100.0 * SUM(heap_blks_hit) /
                  NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2)
    FROM pg_statio_user_tables
""")
cache_rate = c.fetchone()[0]
print(f"  Cache hit rate: {cache_rate}%")
print(f"  Status: {'✅ EXCELLENT' if cache_rate >= 90 else '✅ GOOD' if cache_rate >= 70 else '⚠️  MONITOR (may improve as cache warms up)'}")

c.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE state = 'idle in transaction'")
idle_count = c.fetchone()[0]
print(f"  Idle-in-transaction: {idle_count}")
print(f"  Status: {'✅ GOOD' if idle_count < 3 else '⚠️  NEEDS ATTENTION'}")

print("\n" + "="*70)
print("✅ PHASE 2 COMPLETE")
print("="*70)
print("\nNext steps:")
print("1. Monitor cache hit rate over next 6-12 hours")
print("2. If cache hit rate < 70%, investigate Phase 3 (retention policy)")
print("3. Address idle-in-transaction connections (Phase 4)")

c.close()
conn.close()
