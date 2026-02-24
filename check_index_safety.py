#!/usr/bin/env python3
import os, psycopg2
from datetime import datetime, timezone

conn = psycopg2.connect(os.environ['DATABASE_URL'])
c = conn.cursor()

print("\n" + "="*70)
print("INDEX DROP SAFETY AUDIT")
print("="*70)

# 1. Stats age
c.execute("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
stats_reset = c.fetchone()[0]
if stats_reset:
    age_days = (datetime.now(timezone.utc) - stats_reset).days
    print(f"\n1. Statistics age: {age_days} days (reset: {stats_reset})")
    if age_days < 7:
        print("   ❌ UNSAFE: Too recent!")
        safety = "UNSAFE"
    elif age_days < 30:
        print("   ⚠️  CAUTION: <30 days")
        safety = "CAUTION"
    else:
        print(f"   ✅ SAFE: {age_days} days is mature")
        safety = "SAFE"
else:
    print("\n1. Statistics age: NEVER RESET (since DB creation)")
    print("   ✅ SAFE: Full history available")
    safety = "SAFE"

# 2. Totals
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes")
total = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0")
unused = c.fetchone()[0]
print(f"\n2. Index counts: {total} total, {unused} unused ({100.0*unused/total:.1f}%)")

# 3. By category
print("\n3. Unused index breakdown:")
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0 AND indexrelname LIKE '%_pkey'")
pkey = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0 AND (indexrelname LIKE '%_key' OR indexrelname LIKE 'uq_%')")
unique = c.fetchone()[0]
c.execute("SELECT COUNT(*), pg_size_pretty(SUM(pg_relation_size(indexrelid))) FROM pg_stat_user_indexes WHERE idx_scan = 0 AND indexrelname NOT LIKE '%_pkey' AND indexrelname NOT LIKE '%_key' AND indexrelname NOT LIKE 'uq_%'")
regular, size = c.fetchone()

print(f"   Primary keys: {pkey} - ❌ NEVER DROP")
print(f"   Unique constraints: {unique} - ❌ NEVER DROP")
print(f"   Regular indexes: {regular} ({size}) - ✅ SAFE IF stats mature")

# 4. Top unsafe drops (if any were done)
print("\n4. VERIFICATION - Known indexes that SHOULD exist:")
critical_indexes = [
    ('markets', 'markets_pkey'),
    ('outcomes', 'outcomes_pkey'),
    ('orderbook_snapshots', 'orderbook_snapshots_pkey'),
    ('signals', 'signals_pkey'),
]
all_exist = True
for table, idx in critical_indexes:
    c.execute("SELECT 1 FROM pg_indexes WHERE tablename = %s AND indexname = %s", (table, idx))
    if c.fetchone():
        print(f"   ✅ {table}.{idx} exists")
    else:
        print(f"   ❌ {table}.{idx} MISSING!")
        all_exist = False

if not all_exist:
    print("\n   ⚠️  CRITICAL: Some primary keys are missing! Database may be broken!")

# 5. Top 10 safe to drop
print("\n5. TOP 10 LARGEST UNUSED (safe to drop if stats mature):")
c.execute("""
    SELECT relname, indexrelname, pg_size_pretty(pg_relation_size(indexrelid)), idx_scan
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE '%_pkey'
    AND indexrelname NOT LIKE '%_key'
    AND indexrelname NOT LIKE 'uq_%'
    ORDER BY pg_relation_size(indexrelid) DESC
    LIMIT 10
""")
for i, row in enumerate(c.fetchall(), 1):
    print(f"   {i}. {row[0]}.{row[1]}: {row[2]}")

# 6. Recommendation
print("\n6. RECOMMENDATION:")
if safety == "SAFE":
    print(f"   ✅ Statistics are mature - safe to drop {regular} regular unused indexes")
    print(f"   📦 Total space to reclaim: {size}")
elif safety == "CAUTION":
    print(f"   ⚠️  Wait 30+ days before dropping - some indexes might be used monthly")
else:
    print(f"   ❌ DO NOT DROP - statistics too recent!")

print("\n" + "="*70)
print("AUDIT COMPLETE")
print("="*70)

c.close()
conn.close()
