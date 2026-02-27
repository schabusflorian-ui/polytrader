# Phase 1 Database Cleanup - Full Instructions

Since Railway's internal database URL isn't accessible from outside the network, here are your options:

## Option 1: Deploy as One-Off Task (EASIEST)

Run these commands in your terminal:

```bash
cd /Users/florianschabus/polytrader

# Create a one-off Python task
railway run --detach python3 << 'SCRIPT'
import os
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

# This script runs inside Railway's network and can access postgres.railway.internal
database_url = os.environ['DATABASE_URL']
conn = psycopg2.connect(database_url)
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
cursor = conn.cursor()

print("="*70)
print("PHASE 1: DATABASE CLEANUP")
print("="*70)

# Step 1: Kill idle-in-transaction connections
print("\n1. Killing idle-in-transaction connections...")
cursor.execute("""
    SELECT pg_terminate_backend(pid), pid
    FROM pg_stat_activity
    WHERE state = 'idle in transaction'
    AND NOW() - state_change > INTERVAL '5 minutes'
""")
print(f"Killed {cursor.rowcount} connections")

# Step 2: VACUUM tables
tables = ['orderbook_snapshots', 'ohlcv_bars', 'strategy_results', 'flow_metrics']
print("\n2. Running VACUUM ANALYZE...")
for table in tables:
    print(f"  - {table}...", end=" ")
    cursor.execute(f"VACUUM ANALYZE {table}")
    print("✓")

# Step 3: Check results
print("\n3. Results:")
cursor.execute("""
    SELECT
        ROUND(100.0 * SUM(heap_blks_hit) / NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2) AS cache_hit_pct
    FROM pg_statio_user_tables
""")
cache_hit = cursor.fetchone()[0]
print(f"  Cache hit rate: {cache_hit}%")

cursor.execute("""
    SELECT SUM(n_dead_tup) FROM pg_stat_user_tables
""")
dead_rows = cursor.fetchone()[0]
print(f"  Dead rows: {dead_rows}")

print("\n✅ PHASE 1 COMPLETE")
cursor.close()
conn.close()
SCRIPT
```

## Option 2: Use Railway Dashboard

1. Go to https://railway.app/project/[your-project-id]
2. Click on any service (e.g., insider-detection)
3. Go to "Settings" tab
4. Scroll to "One-off Commands"
5. Add a new command:
   - Name: `phase1-cleanup`
   - Command: `python3 scripts/maintenance/run_phase1_local.py`
6. Click "Run Command"

## Option 3: SSH Into Railway Container

```bash
railway ssh

# Once inside the container:
python3 scripts/maintenance/run_phase1_local.py
```

## Option 4: Use the Inline Script Below

Copy and paste this entire block into your terminal:

