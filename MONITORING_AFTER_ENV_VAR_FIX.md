# Monitoring After Environment Variable Fix

**Date**: 2026-02-24
**Action Taken**: Set DB_ASYNC_POOL_SIZE=15 and DB_ASYNC_MAX_OVERFLOW=10
**Status**: ✅ Variables set, awaiting verification

---

## Timeline: What to Expect

### Immediate (0-15 minutes after setting variables)

**✅ Step 1: Verify Service Restarted**

The service should have automatically restarted when you set the environment variables.

**How to check**:
1. Go to Railway Dashboard: https://railway.app
2. Navigate: sublime-learning → production → factor-calculation
3. Click: **"Deployments"** tab
4. Look for: Most recent deployment (should be timestamped when you set vars)
5. Status should show: **"Success"** or **"Active"**

**Expected**: Service restarted within 1-2 minutes of setting variables

---

### 0-15 Minutes: Check Initialization Logs

**✅ Step 2: Verify New Pool Size Loaded**

**How to check**:
1. In Railway dashboard, click: **"Logs"** tab
2. Search for: `"async_pool_size"` or `"factor_calculation_service_initialized"`
3. Look for log line showing pool configuration

**What you should see**:
```json
{
  "event": "factor_calculation_service_initialized",
  "tier1_max_concurrent": 10,
  "tier2_max_concurrent": 20,
  "incremental_updates": true
}
```

Or in database connection logs:
```
async_pool_size=15, async_max_overflow=10
```

**What you DON'T want to see**:
```
async_pool_size=10, async_max_overflow=5  # ← OLD VALUES (fix didn't work)
```

**If you see old values**:
- Variables didn't take effect
- Try restarting the service manually (Deployments → Redeploy)

---

### 15-30 Minutes: First Tier 1 Run

**⏳ Step 3: Wait for First Tier 1 Run**

Tier 1 runs every 15 minutes for top 100 markets.

**Timeline**:
- Service restart: Let's say 12:00 (when you set vars)
- First Tier 1 run: ~12:15 (15 min later)

**What to watch for**:
```json
{
  "event": "factor_tier1_run",
  "market_count": 100,
  "factors_stored": 100,
  "cache_hit_rate_pct": 0.0,  // First run = 0% expected
  "duration_seconds": 8.5
}
```

**Success indicators**:
- ✅ Run completes without errors
- ✅ ~100 factors stored
- ✅ Duration: 5-10 minutes
- ⚠️ Cache hit rate 0% is EXPECTED on first run

**Failure indicators**:
- ❌ Connection errors in logs
- ❌ Very few factors stored (<50)
- ❌ Duration >15 minutes

---

### 30-45 Minutes: Second Tier 1 Run (CRITICAL VALIDATION)

**🎯 Step 4: Verify Cache Working**

**Timeline**: 15 minutes after first Tier 1 run

**What to watch for**:
```json
{
  "event": "factor_tier1_run",
  "market_count": 100,
  "cache_hit_rate_pct": 35.0,  // Should be 30-50%
  "skipped": 35,
  "factors_stored": 65,
  "duration_seconds": 4.2
}
```

**Success indicators**:
- ✅ **Cache hit rate: 30-50%** (proves incremental updates working)
- ✅ Duration faster than first run (~3-5 min)
- ✅ No connection errors

**This validates Phase 4 optimizations are working!**

---

### 60-75 Minutes: First Tier 2 Run (CONNECTION POOL TEST)

**🔥 Step 5: The Big Test - Tier 2 with 20 Concurrent Tasks**

This is where the connection pool issue happened before (11:42-11:45 UTC).

**Timeline**: 60 minutes after service restart

**What to watch for in factor-calculation logs**:
```json
{
  "event": "factor_tier2_run",
  "market_count": 11234,
  "cache_hit_rate_pct": 0.0,  // First run = 0% expected
  "factors_stored": 10982,
  "failed": 252,
  "duration_seconds": 842.3,  // ~14 minutes
  "p95_ms": 48.5
}
```

**What to watch for in PostgreSQL logs**:
```bash
# Go to Railway Dashboard → postgresql service → Logs
# Look for these ERRORS (you DON'T want to see them):
```

**❌ BAD (means fix didn't work)**:
```
could not receive data from client: Connection reset by peer
unexpected EOF on client connection with an open transaction
```

**✅ GOOD (means fix worked)**:
- No connection errors
- Checkpoint durations <10 seconds
- Normal database activity

**Success indicators**:
- ✅ **No connection reset errors** (most important!)
- ✅ Tier 2 completes in <20 minutes
- ✅ 10,000+ factors stored
- ✅ P95 latency <100ms (ideally <50ms)
- ✅ Database checkpoints <10 seconds

**Failure indicators**:
- ❌ "Connection reset by peer" errors return
- ❌ Tier 2 times out or takes >30 minutes
- ❌ Database checkpoint durations >30 seconds
- ❌ Very few factors stored (<5,000)

---

### 120-135 Minutes: Second Tier 2 Run (FINAL VALIDATION)

**🎯 Step 6: Verify Everything Working Perfectly**

**Timeline**: 60 minutes after first Tier 2 run (2 hours after restart)

**What to watch for**:
```json
{
  "event": "factor_tier2_run",
  "market_count": 11234,
  "cache_hit_rate_pct": 67.8,  // Should be 60-80%!
  "skipped": 7612,
  "factors_stored": 3370,
  "failed": 252,
  "duration_seconds": 12.3,  // ~12 minutes - FAST!
  "p95_ms": 42.8
}
```

**Success indicators**:
- ✅ **Cache hit rate: 60-80%** (CRITICAL - proves incremental updates work)
- ✅ **Duration: <15 minutes** (proves query merging + caching speedup)
- ✅ **No connection errors** (proves pool size fix worked)
- ✅ P95 latency: <50ms
- ✅ Error rate: <5%

**If all these pass: Phase 4 is FULLY VALIDATED! 🎉**

---

## Monitoring Commands

### Option 1: Railway Web Dashboard (EASIEST)

1. **Factor Calculation Logs**:
   - https://railway.app → sublime-learning → production
   - Click: **factor-calculation** service
   - Click: **Logs** tab
   - Live tail automatically enabled

2. **PostgreSQL Logs** (for connection errors):
   - Click: **postgresql** service
   - Click: **Logs** tab
   - Search for: `"connection reset"` or `"checkpoint"`

### Option 2: Local Script (if Railway CLI working)

```bash
# Real-time monitoring
./scripts/monitor_phase4_deployment.sh --follow

# Snapshot check
./scripts/monitor_phase4_deployment.sh
```

### Option 3: Manual Railway CLI

```bash
# Factor calculation logs
railway logs --service factor-calculation --follow

# PostgreSQL logs
railway logs --service postgresql --follow | grep -E "(connection reset|checkpoint)"
```

---

## What to Report Back

After **2 hours** from setting the variables, check these milestones:

### Milestone Checklist

**15 min after restart:**
- [ ] Service restarted successfully
- [ ] New pool size loaded (async_pool_size=15)
- [ ] First Tier 1 run completed

**30 min after restart:**
- [ ] Second Tier 1 run completed
- [ ] Cache hit rate: 30-50% (proves caching works)

**60 min after restart:**
- [ ] First Tier 2 run completed
- [ ] No connection reset errors (proves pool fix worked)
- [ ] Factors stored: 10,000+

**120 min after restart:**
- [ ] Second Tier 2 run completed
- [ ] Cache hit rate: 60-80% (proves everything works)
- [ ] Duration: <15 min (proves speedup works)

---

## Quick Status Check Script

Run this to get current status:

```bash
# Check what time service restarted
# Go to Railway Dashboard → factor-calculation → Deployments
# Note the timestamp of most recent deployment

# Add 60 minutes to that time = when first Tier 2 runs
# Add 120 minutes to that time = when second Tier 2 runs

# Example:
# Restart time: 12:00
# First Tier 2: 13:00 (watch for connection errors)
# Second Tier 2: 14:00 (watch for cache hit rate 60-80%)
```

---

## Expected Timeline (Example)

Let's say you set variables at **12:00**:

```
12:00 - ✅ Variables set, service restarts
12:02 - Service fully initialized
12:15 - First Tier 1 run (100 markets, 0% cache)
12:30 - Second Tier 1 run (100 markets, 30-50% cache) ← CACHE VALIDATION
13:00 - First Tier 2 run (11k markets, 0% cache) ← CONNECTION POOL TEST
14:00 - Second Tier 2 run (11k markets, 60-80% cache) ← FULL VALIDATION ✅
```

**Key moments**:
- **12:30** - Validate caching works
- **13:00** - Validate connection pool fix works (no errors)
- **14:00** - Validate entire Phase 4 optimization works

---

## If Something Goes Wrong

### Issue 1: Connection Errors Still Appear at 13:00

**Symptoms**: "Connection reset by peer" during first Tier 2 run

**Diagnosis**:
- Variables didn't take effect
- Check logs show: async_pool_size=10 (old value)

**Fix**:
1. Verify variables in Railway Dashboard → factor-calculation → Variables
2. Manually restart service (Deployments → Redeploy)
3. Wait another 60 min for next Tier 2 run

### Issue 2: Cache Hit Rate Still 0% at 14:00

**Symptoms**: Second Tier 2 shows cache_hit_rate_pct: 0.0

**Diagnosis**:
- Incremental updates not working
- Feature flag might be disabled

**Fix**:
- Check for code issues in factor_calculation_service.py
- Verify timestamp comparison logic

### Issue 3: Very Slow (Duration >30 minutes)

**Symptoms**: Tier 2 taking 45+ minutes despite no connection errors

**Diagnosis**:
- Different bottleneck (not connection pool)
- Possible API rate limiting or database query performance

**Fix**:
- Check for API 429 errors in logs
- Profile query performance
- See DATABASE_CONNECTION_POOL_EXHAUSTION_ANALYSIS.md

---

## Success Criteria Summary

**Phase 4 optimization is SUCCESSFUL if**:

1. ✅ No connection errors during Tier 2 runs
2. ✅ Cache hit rate: 60-80% after second run
3. ✅ Tier 2 duration: <15 minutes
4. ✅ P95 latency: <50ms
5. ✅ Error rate: <5%
6. ✅ Factors stored: >10,000 per Tier 2 run

**If all 6 pass: We can mark Phase 4 as COMPLETE! 🎉**

---

## Next Actions

1. **Now**: Wait 15 minutes, check for first Tier 1 run
2. **+30 min**: Verify cache hit rate 30-50%
3. **+60 min**: Watch Tier 2 run for connection errors
4. **+120 min**: Final validation - cache hit rate 60-80%

**Report back** after 2 hours with:
- Tier 2 completion status
- Any connection errors (yes/no)
- Cache hit rate percentage
- Duration in minutes

**Then we can**:
- Close the connection pool issue ✅
- Mark Phase 4 monitoring as complete ✅
- Move on to investigating the 9.5s latency issue (separate problem)
