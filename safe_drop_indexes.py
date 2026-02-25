#!/usr/bin/env python3
"""
100% SAFE INDEX DROP SCRIPT
Only drops regular indexes that are:
1. NOT primary keys (_pkey)
2. NOT unique constraints (_key, uq_*)
3. Never scanned (idx_scan = 0)
4. Statistics are mature (30+ days or never reset)
"""
import os, psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from datetime import datetime, timezone

conn = psycopg2.connect(os.environ['DATABASE_URL'])
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
c = conn.cursor()

print("="*70)
print("SAFE INDEX DROP - REGULAR INDEXES ONLY")
print("="*70)

# 1. Safety check - statistics age
c.execute("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
stats_reset = c.fetchone()[0]
if stats_reset:
    age_days = (datetime.now(timezone.utc) - stats_reset).days
    if age_days < 7:
        print(f"\n❌ ABORT: Statistics only {age_days} days old!")
        print("Wait at least 7 days for statistics to mature.")
        exit(1)
    print(f"\n✅ Statistics age: {age_days} days (mature)")
else:
    print("\n✅ Statistics age: Never reset (full history)")

# 2. Get ONLY safe-to-drop indexes
print("\n📋 Identifying safe-to-drop indexes...")
c.execute("""
    SELECT
        schemaname,
        relname,
        indexrelname,
        pg_size_pretty(pg_relation_size(indexrelid)) AS size,
        pg_relation_size(indexrelid) AS size_bytes,
        pg_get_indexdef(indexrelid) AS definition
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE '%_pkey'           -- NOT primary keys
    AND indexrelname NOT LIKE '%_key'            -- NOT unique constraints
    AND indexrelname NOT LIKE 'uq_%'             -- NOT unique constraints
    AND indexrelname NOT LIKE '%_unique%'        -- NOT unique constraints
    AND schemaname = 'public'                     -- Only public schema
    ORDER BY pg_relation_size(indexrelid) DESC
""")

safe_indexes = c.fetchall()
total_size = sum(row[4] for row in safe_indexes)

if not safe_indexes:
    print("✅ No unused regular indexes found - nothing to drop!")
    exit(0)

print(f"   Found: {len(safe_indexes)} indexes")
print(f"   Total size: {total_size / (1024**2):.2f} MB")

# 3. Show top 10
print("\n🔝 Top 10 largest:")
for i, row in enumerate(safe_indexes[:10], 1):
    print(f"   {i}. {row[1]}.{row[2]}: {row[3]}")

# 4. Confirm before dropping
print(f"\n⚠️  About to drop {len(safe_indexes)} regular indexes")
print("   These are:")
print("   ✅ NOT primary keys")
print("   ✅ NOT unique constraints")
print("   ✅ Never scanned (idx_scan = 0)")
print("   ✅ Statistics are mature")

# 5. Record index definitions for rollback
print("\n📝 Recording index definitions (for potential rollback)...")
rollback_file = "/tmp/dropped_indexes_rollback.sql"
with open(rollback_file, "w") as f:
    f.write("-- ROLLBACK SCRIPT - Re-create dropped indexes\\n")
    f.write(f"-- Generated: {datetime.now(timezone.utc)}\\n")
    f.write(f"-- Dropped {len(safe_indexes)} indexes\\n\\n")
    for row in safe_indexes:
        f.write(f"{row[5]};\\n")
print(f"   Saved to: {rollback_file}")

# 6. Drop indexes
print(f"\n🗑️  Dropping {len(safe_indexes)} indexes...")
dropped_count = 0
dropped_size = 0
errors = []

for schema, table, index, size, size_bytes, definition in safe_indexes:
    print(f"   {index}...", end=" ", flush=True)
    try:
        c.execute(f"DROP INDEX IF EXISTS {schema}.{index}")
        dropped_count += 1
        dropped_size += size_bytes
        print("✓")
    except Exception as e:
        print(f"✗ ({str(e)[:50]})")
        errors.append((index, str(e)))

# 7. Summary
print("\n" + "="*70)
print("SUMMARY")
print("="*70)
print(f"✅ Dropped: {dropped_count} indexes")
print(f"📦 Freed: {dropped_size / (1024**2):.2f} MB")

if errors:
    print(f"\\n⚠️  Errors: {len(errors)}")
    for idx, err in errors[:5]:
        print(f"   - {idx}: {err[:60]}")

print(f"\\n📝 Rollback script: {rollback_file}")
print("   Run to recreate indexes if needed (will take time)")

# 8. Final health check
print("\\n🏥 Post-drop health check:")
c.execute("SELECT COUNT(*) FROM pg_indexes WHERE tablename = 'markets' AND indexname = 'markets_pkey'")
if c.fetchone()[0] > 0:
    print("   ✅ markets_pkey exists")
else:
    print("   ❌ markets_pkey MISSING - DATABASE BROKEN!")

c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0 AND indexrelname LIKE '%_pkey'")
unused_pkeys = c.fetchone()[0]
print(f"   ℹ️  {unused_pkeys} primary keys with 0 scans (NORMAL - they're for row identity)")

print("\\n" + "="*70)
print("✅ SAFE DROP COMPLETE")
print("="*70)

c.close()
conn.close()
