#!/usr/bin/env python3
import os, psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

conn = psycopg2.connect(os.environ['DATABASE_URL'])
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
c = conn.cursor()

print("="*70)
print("PHASE 1: DATABASE CLEANUP")
print("="*70)

print("\nStep 1: Checking idle-in-transaction connections...")
c.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE state = 'idle in transaction'")
print(f"  Found: {c.fetchone()[0]}")

print("\nStep 2: Killing idle-in-transaction (>5 min)...")
c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND NOW() - state_change > INTERVAL '5 minutes'")
print(f"  Killed: {c.rowcount}")

print("\nStep 3: Dead rows BEFORE VACUUM:")
c.execute("SELECT SUM(n_dead_tup) FROM pg_stat_user_tables")
before = c.fetchone()[0] or 0
print(f"  Total: {before:,}")

print("\nStep 4: Running VACUUM ANALYZE...")
# Updated with correct table names based on actual bloat analysis
for t in ['market_flow_metrics', 'outcomes', 'markets', 'orderbook_snapshots', 'ohlcv_bars', 'strategy_results']:
    print(f"  {t}...", end=" ", flush=True)
    try:
        c.execute(f"VACUUM ANALYZE {t}")
        print("✓")
    except Exception as e:
        print(f"⚠️  (error: {e})")

print("\nStep 5: Dead rows AFTER VACUUM:")
c.execute("SELECT SUM(n_dead_tup) FROM pg_stat_user_tables")
after = c.fetchone()[0] or 0
print(f"  Total: {after:,}")
print(f"  Reclaimed: {before - after:,}")

print("\nStep 6: Cache hit rate:")
c.execute("SELECT ROUND(100.0 * SUM(heap_blks_hit) / NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2) FROM pg_statio_user_tables")
print(f"  {c.fetchone()[0]}%")

print("\n" + "="*70)
print("✅ PHASE 1 COMPLETE")
print("="*70)

c.close()
conn.close()
