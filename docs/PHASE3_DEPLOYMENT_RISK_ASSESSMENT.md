# Phase 3 Deployment Risk Assessment

**Date:** 2026-02-07
**Commits to Deploy:** 6 commits ahead of origin/main
**Risk Level:** MEDIUM (requires schema changes on Railway)

---

## Overview

Before deploying Phase 3 changes to Railway, let's assess potential issues and mitigation strategies.

---

## Phase 3.1: Repository Migration (Commit 4374338)

### Changes
- Deleted `src/polytrader/data/storage/repositories.py` (2,432 lines)
- Migrated to modular pattern in `repositories/` directory
- Updated imports in `__init__.py`

### ⚠️ Potential Issues

**1. Import Errors**
- **Risk:** Code still importing from old monolithic file
- **Impact:** Runtime errors, service crash
- **Likelihood:** LOW (we updated __init__.py exports)

**Verification:**
```bash
# Check for any remaining imports of deleted file
grep -r "from polytrader.data.storage.repositories import" src/ --include="*.py" | grep -v "__init__"
# Should only show imports from __init__.py, not direct file imports
```

**2. Circular Import Issues**
- **Risk:** Modular structure creates circular dependencies
- **Impact:** Import errors on startup
- **Likelihood:** LOW (repository pattern is designed to avoid this)

**Mitigation:**
- Run local smoke test before deploying
- Check Railway logs for import errors immediately after deployment

---

## Phase 3.2: Schema Cleanup (Commit 78a416d - partial)

### Changes
- Migration 046: Drops 19 unused tables
- Updated `bandit_allocator.py` to disable DB persistence

### ⚠️ Potential Issues

**1. Migration 046 Not Applied on Railway**
- **Risk:** Migration file exists but hasn't been applied yet
- **Impact:** Tables still exist on Railway (no issue, just not cleaned up)
- **Likelihood:** HIGH (we created migration but haven't run it)

**Current State:**
- **Local:** Migration 046 created (not applied)
- **Railway:** Old schema (103 tables)

**2. Code References to Removed Tables**
- **Risk:** 7 files still reference removed tables (documented in PHASE3_TASK2_CODE_UPDATES.md)
- **Impact:** If migration 046 IS applied, those 7 files will fail
- **Likelihood:** MEDIUM

**Files Still Referencing Removed Tables:**
1. `orchestration/automated_ranking_loop.py` - `capital_allocation_history`
2. `analytics/indicators/indicator_calculator.py` - `indicator_values`
3. `signals/polymarket/strategy_lifecycle.py` - `strategy_lifecycle_events`
4. `signals/polymarket/strategy_comparison.py` - `live_strategy_metrics`
5. `data/collectors/cross_platform_data_collector.py` - `opportunity_snapshots`
6. `signals/polymarket/regime_detector.py` - `market_regime_history`
7. `optimization/online_learning_engine.py` - `strategy_parameter_history`

**Impact Analysis:**
- All 7 files use removed tables for **optional features** (logging/caching)
- Code will raise exceptions if it tries to INSERT/SELECT from missing tables
- **BUT:** bandit_allocator.py (the main one) is already updated

**Mitigation:**
- **Option 1 (SAFE):** DON'T apply migration 046 yet, deploy code first
- **Option 2:** Update all 7 files before deploying
- **Option 3:** Deploy code, monitor logs, update files if errors occur

**RECOMMENDATION:** Deploy code WITHOUT applying migration 046 initially. Monitor for a few days, then apply migration.

---

## Phase 3.3: Bootstrap/Migration Alignment (Commit 78a416d)

### Changes
- Updated `bootstrap-database.py` to match migration 017
- Added 5 missing tables (trader_market_activity, whale_alerts, etc.)
- Created migration 047 to fix existing databases

### ⚠️ Potential Issues

**1. Railway Database Already Bootstrapped**
- **Risk:** Railway DB was bootstrapped with OLD schema (before our fix)
- **Impact:** Schema mismatch - code expects new columns, DB has old columns
- **Likelihood:** HIGH (if Railway was bootstrapped before this change)

**Verification:**
```bash
# Check Railway database for column names
railway run psql $DATABASE_URL -c "SELECT column_name FROM information_schema.columns WHERE table_name='trader_profiles' ORDER BY ordinal_position;"
```

**Expected OLD columns (PROBLEM):**
- `trade_count` (should be `total_trades`)
- `first_seen_at` (should be `first_trade_date`)
- Missing 15+ columns from migration 017

**Expected NEW columns (GOOD):**
- `total_trades`
- `first_trade_date`
- All 25 columns from migration 017

**2. Migration 047 Not Applied**
- **Risk:** Migration 047 fixes the schema mismatch, but it's not applied yet
- **Impact:** If Railway has old schema, code will crash with `UndefinedColumnError`
- **Likelihood:** HIGH

**Critical Decision:**
```
IF Railway has old schema:
  → MUST apply migration 047 BEFORE deploying code
  → OR: Drop/recreate database with new bootstrap

IF Railway has correct schema already:
  → Safe to deploy
```

**Mitigation:**
```bash
# BEFORE deploying:
1. Check Railway schema version
   railway run python deployment/railway/check_schema_version.py

2a. IF schema is WRONG:
    railway run psql $DATABASE_URL -f migrations/047_fix_bootstrap_schema_mismatch.sql

2b. IF schema is CORRECT:
    Safe to proceed

3. Verify fix
   railway run python deployment/railway/check_schema_version.py
   # Should show: ✓ SCHEMA CHECK PASSED
```

---

## Phase 3.4: Scheduler Overlap Resolution (Commit 5d118d1)

### Changes
- Removed manual time checks from main loop
- Scheduler-only timing architecture
- Removed 6 timestamp tracking variables

### ⚠️ Potential Issues

**1. Tasks Never Execute**
- **Risk:** Scheduler doesn't run tasks (bug in scheduler)
- **Impact:** No market discovery, no signal generation, no trading
- **Likelihood:** VERY LOW (scheduler was already working)

**Symptoms:**
- No "market_discovery_started" logs
- No "signal_generation_started" logs
- No trades executed

**2. Tasks Run Too Frequently**
- **Risk:** Scheduler misconfigured, runs every second instead of every 5 minutes
- **Impact:** Excessive API calls, rate limiting, high costs
- **Likelihood:** VERY LOW (intervals unchanged)

**3. Missing First Execution**
- **Risk:** Scheduler only runs tasks after first interval elapses
- **Impact:** No market discovery for first 5 minutes after startup
- **Likelihood:** MEDIUM (possible)

**Old Behavior:**
```
00:00 → Startup → Main loop immediately checks → Discovers markets
```

**New Behavior:**
```
00:00 → Startup → Scheduler starts
00:05 → Scheduler fires → Discovers markets (5 min delay)
```

**Mitigation:**
- Monitor logs for "market_discovery_started" within 5-10 minutes of startup
- If needed: Manually trigger discovery once: `curl http://railway-url/api/v1/admin/discover`

**4. Heartbeat Still Works**
- **Risk:** Main loop now does `pass` - does heartbeat still get recorded?
- **Impact:** Railway thinks service is dead, restarts unnecessarily
- **Likelihood:** LOW (heartbeat is recorded after _trading_cycle, not inside)

**Code Review:**
```python
# Line 780-800 in trading_loop.py
while self.running:
    loop_start = datetime.utcnow()
    await self._trading_cycle()  # Now does 'pass'
    loop_duration = (datetime.utcnow() - loop_start).total_seconds()

    # Heartbeat is AFTER cycle - should still work
    self.heartbeat.beat(
        cycle_duration_seconds=loop_duration,
        metadata={"cycle_type": "trading"},
    )
```

**Verdict:** Heartbeat should still work (beat() called after cycle).

---

## Other Commits in This Push

### Commit 27a578b: Phase 4 - Regime Auto-Switching
- **Risk:** New feature, not yet active
- **Impact:** None (feature flag controlled)
- **Likelihood:** NONE

### Commit 4374338: Phase 5 - Agent Autonomy
- **Risk:** New feature, not yet active
- **Impact:** None (feature flag controlled)
- **Likelihood:** NONE

### Commit 812e5ad: Phase 3 Validation Fixes
- **Risk:** Bug fixes
- **Impact:** Positive (fixes existing issues)
- **Likelihood:** NONE

---

## Overall Risk Assessment

### Critical Risks (MUST Address Before Deploy)

**🔴 HIGH: Railway Schema Mismatch**
- **Issue:** Railway DB may have old schema (trade_count vs total_trades)
- **Action Required:**
  1. Check schema: `railway run python deployment/railway/check_schema_version.py`
  2. If mismatch: Apply migration 047 BEFORE deploying code
  3. Verify fix worked

**🟡 MEDIUM: Removed Tables Still Referenced**
- **Issue:** 7 files reference tables we plan to remove
- **Action Required:**
  - DON'T apply migration 046 yet (leave tables in place)
  - Monitor logs after deploy for table-related errors
  - Apply migration 046 later after verifying no issues

### Non-Critical Risks (Monitor After Deploy)

**🟢 LOW: First Execution Delay**
- **Issue:** Tasks won't run until first scheduler interval (5 min delay)
- **Monitoring:** Check logs for task execution within 10 minutes
- **Fallback:** Manually trigger if needed

**🟢 LOW: Import Errors**
- **Issue:** Missed imports from deleted monolithic file
- **Monitoring:** Check Railway startup logs for import errors
- **Fallback:** Rollback deployment if critical imports fail

---

## Pre-Deployment Checklist

### On Railway (Before Push)

**1. Check Current Schema**
```bash
railway run python deployment/railway/check_schema_version.py
```

**Expected Output (GOOD):**
```
✓ SCHEMA CHECK PASSED
All tables have expected columns.
```

**Expected Output (BAD):**
```
✗ SCHEMA MISMATCH DETECTED
Checking trader_profiles... ✗
  Missing columns: total_trades, first_trade_date
  Extra columns: trade_count, first_seen_at
```

**2. If Schema Mismatch Detected:**
```bash
# Backup database first
railway run pg_dump $DATABASE_URL > railway_backup_$(date +%Y%m%d).sql

# Apply fix migration
railway run psql $DATABASE_URL -f migrations/047_fix_bootstrap_schema_mismatch.sql

# Verify fix
railway run python deployment/railway/check_schema_version.py
# Should now show: ✓ SCHEMA CHECK PASSED
```

**3. Document Current State**
```bash
# Check table count
railway run psql $DATABASE_URL -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';"
# Expected: ~84 tables (if migration 046 NOT applied)
# OR: ~103 tables (if old schema still)

# Check for bandit_state table
railway run psql $DATABASE_URL -c "SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_name='bandit_state');"
# Expected: t (true) - table should still exist until we apply migration 046
```

### After Push (Deployment)

**1. Monitor Railway Logs (First 5 Minutes)**
```bash
railway logs --follow
```

**Look for:**
- ✅ `trading_orchestrator_started` - Service started successfully
- ✅ `scheduled_tasks_setup_completed` - Scheduler initialized
- ✅ No `ImportError` or `UndefinedColumnError` messages
- ✅ Heartbeat files being created

**2. Monitor Task Execution (First 10 Minutes)**
```bash
railway logs | grep "market_discovery_started\|signal_generation_started\|resolution_monitoring_started"
```

**Expected:**
- Tasks should start executing within 5-15 minutes (scheduler intervals)
- Clean intervals (5 min, 15 min) - no duplicates

**3. Check Health Endpoint**
```bash
curl https://your-railway-url.railway.app/health
```

**Expected:**
```json
{
  "status": "healthy",
  "running": true,
  "scheduled_tasks": 25,  // Approximate
  "uptime_seconds": 300
}
```

**4. Monitor for Errors (First Hour)**
```bash
railway logs | grep -i "error\|exception\|failed" | grep -v "test\|debug"
```

**Red flags:**
- `UndefinedColumnError: column "trade_count" does not exist` → Schema mismatch
- `relation "bandit_state" does not exist` → Migration 046 applied too early
- `ImportError: cannot import name` → Repository migration issue
- `No module named 'polytrader.data.storage.repositories'` → Import issue

---

## Rollback Plan

### If Critical Errors Occur

**1. Immediate Rollback (Code)**
```bash
# Rollback to previous commit
git revert HEAD~6..HEAD
git push origin main --force

# OR: Redeploy previous working commit
git checkout <previous-working-commit>
git push origin main --force
```

**2. Database Rollback (If Migration 047 Applied)**
```bash
# Restore from backup
railway run pg_restore -d $DATABASE_URL railway_backup_YYYYMMDD.sql

# OR: Manually revert migration 047 changes
railway run psql $DATABASE_URL <<EOF
ALTER TABLE trader_profiles RENAME COLUMN total_trades TO trade_count;
ALTER TABLE trader_profiles RENAME COLUMN first_trade_date TO first_seen_at;
-- etc. (see migration 047 for full revert)
EOF
```

**3. Verify Rollback**
```bash
railway logs --follow
# Should show: trading_orchestrator_started
# Should NOT show: errors
```

---

## Deployment Strategy Recommendation

### Conservative Approach (RECOMMENDED)

**Step 1: Pre-Deploy Verification**
1. Check Railway schema version
2. Apply migration 047 if needed
3. Verify schema fix worked
4. Create database backup

**Step 2: Deploy Code**
1. Push commits to Railway
2. Monitor logs for 10 minutes
3. Verify tasks executing correctly
4. Check health endpoint

**Step 3: Monitor for 24 Hours**
- Watch for errors in logs
- Monitor task execution intervals
- Check for UndefinedColumnError
- Verify no duplicate task executions

**Step 4: Apply Migration 046 (Later)**
- Wait 2-3 days for stability
- Apply migration 046 to remove unused tables
- Monitor for errors from the 7 files still referencing removed tables

### Aggressive Approach (NOT RECOMMENDED)

Apply migration 046 immediately:
- Higher risk of errors from 7 files
- Harder to rollback (data deleted)
- No benefit to rushing this

---

## Success Criteria

### Deployment Successful If:

✅ Service starts without import errors
✅ Scheduler sets up all tasks successfully
✅ Tasks execute at correct intervals (5, 15 min)
✅ No UndefinedColumnError in logs
✅ Heartbeat files created every loop
✅ Health endpoint returns healthy status
✅ No duplicate task executions
✅ Events published to event bus correctly

### Deployment Failed If:

❌ Import errors on startup
❌ UndefinedColumnError (schema mismatch)
❌ Tasks never execute (scheduler broken)
❌ Tasks execute twice (overlap not fixed)
❌ Service crashes repeatedly
❌ No heartbeat (Railway restarts service)

---

## Conclusion

**Overall Risk Level:** MEDIUM

**Primary Risk:** Railway database schema mismatch (Phase 3.3)

**Recommendation:**
1. **BEFORE pushing:** Check Railway schema, apply migration 047 if needed
2. **PUSH commits:** Deploy code to Railway
3. **MONITOR closely:** First 10 minutes for errors
4. **WAIT on migration 046:** Don't remove tables yet (2-3 days)
5. **ROLLBACK if needed:** Clear rollback plan ready

**Go/No-Go Decision:**
- ✅ **GO** if schema check passes or migration 047 fixes it
- ❌ **NO-GO** if unable to fix schema mismatch
- ❌ **NO-GO** if backup failed

---

**Next Step:** Run pre-deployment schema check on Railway now?
