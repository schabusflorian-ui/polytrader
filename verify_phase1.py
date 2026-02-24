#!/usr/bin/env python3
import os, psycopg2

conn = psycopg2.connect(os.environ['DATABASE_URL'])
c = conn.cursor()

print("="*70)
print("PHASE 1 VERIFICATION")
print("="*70)

print("\n1. Idle-in-transaction connections:")
c.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE state = 'idle in transaction'")
idle_count = c.fetchone()[0]
print(f"   Current: {idle_count}")
print(f"   Status: {'✅ GOOD' if idle_count < 5 else '⚠️  NEEDS ATTENTION'}")

print("\n2. Dead rows:")
c.execute("SELECT SUM(n_dead_tup) FROM pg_stat_user_tables")
dead_rows = c.fetchone()[0] or 0
print(f"   Total: {dead_rows:,}")
print(f"   Status: {'✅ GOOD' if dead_rows < 100000 else '⚠️  HIGH'}")

print("\n3. Dead rows by table:")
c.execute("""
    SELECT relname, n_dead_tup, n_live_tup,
           ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 2) AS dead_pct
    FROM pg_stat_user_tables
    WHERE n_dead_tup > 100
    ORDER BY n_dead_tup DESC
    LIMIT 5
""")
for row in c.fetchall():
    print(f"   {row[0]}: {row[1]:,} dead ({row[3]}%)")

print("\n4. Cache hit rate:")
c.execute("""
    SELECT ROUND(100.0 * SUM(heap_blks_hit) /
                  NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2)
    FROM pg_statio_user_tables
""")
cache_rate = c.fetchone()[0]
print(f"   {cache_rate}%")
print(f"   Status: {'✅ EXCELLENT' if cache_rate >= 90 else '✅ GOOD' if cache_rate >= 70 else '⚠️  NEEDS IMPROVEMENT'}")

print("\n5. Connection pool:")
c.execute("""
    SELECT state, COUNT(*)
    FROM pg_stat_activity
    WHERE state IS NOT NULL
    GROUP BY state
    ORDER BY COUNT(*) DESC
""")
for row in c.fetchall():
    print(f"   {row[0]}: {row[1]}")

print("\n6. Last VACUUM times:")
c.execute("""
    SELECT relname,
           last_vacuum,
           last_autovacuum,
           GREATEST(last_vacuum, last_autovacuum) AS last_vacuum_any
    FROM pg_stat_user_tables
    WHERE relname IN ('orderbook_snapshots', 'ohlcv_bars', 'strategy_results', 'flow_metrics')
    ORDER BY relname
""")
print(f"   Table                    | Last Manual VACUUM      | Last Auto VACUUM        | Most Recent")
print(f"   " + "-"*100)
for row in c.fetchall():
    manual = str(row[1]) if row[1] else 'Never'
    auto = str(row[2]) if row[2] else 'Never'
    recent = str(row[3]) if row[3] else 'Never'
    print(f"   {row[0]:24} | {manual:23} | {auto:23} | {recent}")

print("\n" + "="*70)
print("✅ VERIFICATION COMPLETE")
print("="*70)

c.close()
conn.close()
