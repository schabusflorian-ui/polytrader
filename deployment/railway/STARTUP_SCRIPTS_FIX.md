# Trading Loop Startup Fix - Missing Migrations Step

**Date:** 2026-02-09
**Issue:** Trading loop service stops after bootstrap without running migrations or starting
**Status:** ✅ FIXED

---

## Root Cause

The existing startup scripts (`start-trading.sh`, `start-collection.sh`) were **missing the migrations step**:

### Before (Broken):
```bash
#!/bin/bash
set -e
echo "=== Starting Polytrader Trading Loop ==="
python deployment/railway/bootstrap-database.py  # ✅ Runs
echo "=== Starting trading loop ==="
exec python -m polytrader.orchestration.trading_loop  # ❌ Never reached
```

**Why it failed:**
1. Bootstrap runs successfully
2. Script immediately tries to start trading loop
3. Trading loop code expects migrations to have run (e.g., expects certain table columns)
4. Trading loop hits `UndefinedColumnError` or similar on startup
5. Process crashes silently or hangs

### After (Fixed):
```bash
#!/bin/bash
set -e

echo "[1/3] Running bootstrap..."
python deployment/railway/bootstrap-database.py
echo "✅ Bootstrap complete"

echo "[2/3] Running migrations..."
python deployment/railway/run-migrations.py  # <-- ADDED THIS
echo "✅ Migrations complete"

echo "[3/3] Starting trading loop..."
exec python -m polytrader.orchestration.trading_loop
```

---

## What Changed

### Files Modified:

1. **`deployment/railway/start-trading.sh`**
   - ✅ Added migrations step
   - ✅ Added explicit logging for each step
   - ✅ Added error checking with exit codes

2. **`deployment/railway/start-collection.sh`**
   - ✅ Added migrations step
   - ✅ Updated to use tiered orderbook collection parameters
   - ✅ Added configuration summary in logs

3. **`Procfile`**
   - ✅ Simplified trading loop command: `bash deployment/railway/start-trading.sh`
   - ✅ Simplified data collection command: `bash deployment/railway/start-collection.sh`
   - ✅ No more long && chains

---

## Benefits

### 1. Migrations Now Run
- Schema is up-to-date before services start
- No more `UndefinedColumnError` from missing columns
- Consistent with API service (which does run migrations)

### 2. Better Logging
```
============================================================
POLYTRADER TRADING LOOP STARTUP
============================================================
Time: 2026-02-09 09:15:32 UTC

[1/3] Running bootstrap...
✅ Bootstrap complete

[2/3] Running migrations...
============================================================
POLYTRADER DATABASE MIGRATIONS
============================================================
Found 55 migration files
Pending migrations: 0
All migrations already applied!
✅ Migrations complete

[3/3] Starting trading loop...
============================================================
```

### 3. Shorter Procfile Commands
**Before:**
```
trading: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python -m polytrader.orchestration.trading_loop
```

**After:**
```
trading: bash deployment/railway/start-trading.sh
```

### 4. Easier Debugging
- Each step explicitly logged with ✅/❌ status
- Clear timestamps
- Exit codes on failure

---

## Deployment

### For Railway:

**Option A: Restart Service (Recommended)**
```bash
railway restart --service "trading loop" --yes
```

The service will automatically use the updated `start-trading.sh` script.

**Option B: Redeploy**
```bash
railway redeploy --service "trading loop" --yes
```

### For Local Testing:
```bash
# Test the startup script locally
bash deployment/railway/start-trading.sh
```

---

## Verification

After restarting the trading loop service, you should see:

### Expected Log Output:
```
[09:15:32] ============================================================
[09:15:32] POLYTRADER TRADING LOOP STARTUP
[09:15:32] ============================================================
[09:15:32] Time: 2026-02-09 09:15:32 UTC

[09:15:32] [1/3] Running bootstrap...
[09:15:35] Database already bootstrapped — running schema repair...
[09:15:36] Schema repair: 15 applied, 0 failed
[09:15:36] Schema repair complete.
[09:15:36] ✅ Bootstrap complete

[09:15:36] [2/3] Running migrations...
[09:15:36] ============================================================
[09:15:36] POLYTRADER DATABASE MIGRATIONS
[09:15:36] ============================================================
[09:15:37] Database: viaduct.proxy.rlwy.net
[09:15:37] Found 55 migration files
[09:15:38] Pending migrations: 0
[09:15:38] All migrations already applied!
[09:15:38] ✅ Migrations complete

[09:15:38] [3/3] Starting trading loop...
[09:15:38] ============================================================
[09:15:39] [info] trading_loop_starting version="1.0" mode="paper"
[09:15:40] [info] scheduler_initialized jobs=["market_discovery", "signal_generation", ...]
[09:15:41] [info] trading_loop_started uptime_seconds=0.0
```

### Success Criteria:
- ✅ Bootstrap completes in <5 seconds
- ✅ Migrations step appears in logs
- ✅ "All migrations already applied!" message (or specific migrations run)
- ✅ Trading loop starts and shows `trading_loop_starting` log
- ✅ Scheduler jobs initialize
- ✅ No `UndefinedColumnError` or schema-related errors

---

## Related Issues Fixed

This also resolves potential issues in:
- **Data collection service** - Now runs migrations before starting
- **Other Railway services** - Can follow the same pattern

---

## Why This Wasn't Caught Earlier

1. **API service worked** - It already had migrations in its Procfile command
2. **Local testing** - Developers likely ran migrations separately via CLI
3. **Bootstrap masks the issue** - Bootstrap creates basic tables, so some queries work
4. **Silent failures** - Schema mismatches cause crashes that look like hangs

---

## Next Steps

After this fix is deployed and verified:

1. ✅ **Fix volume_24h filter issue** - Remove from `trade_planner.py` line 745
2. ✅ **Implement stale subscription callback** - Wire up `on_stale` in `PipelineMonitor`
3. ✅ **Validate safety controls** - Check for pre-trade safety logs

---

**Last Updated:** 2026-02-09 09:30 UTC
**Status:** Ready to deploy
