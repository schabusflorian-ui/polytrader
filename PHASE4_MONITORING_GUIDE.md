# Phase 4 Monitoring Guide

**Date:** 2026-02-24
**Status:** Deployed - Awaiting First Tier 1/Tier 2 Runs
**Expected First Logs:** Within 15 minutes (Tier 1) and 60 minutes (Tier 2)

---

## Current Status

✅ **Phase 4 deployed successfully** (commit `ab620f4`)
⏳ **Awaiting first factor calculation runs** to validate performance
📊 **No logs found yet** - Service just restarted, first run pending

---

## Quick Start: Monitoring Commands

### Option 1: Automated Monitoring Script (Recommended)

```bash
# Run snapshot check (shows recent logs)
./scripts/monitor_phase4_deployment.sh

# Run real-time monitoring (watch live)
./scripts/monitor_phase4_deployment.sh --follow
```

### Option 2: Manual Railway CLI

```bash
# Real-time log streaming (all logs)
railway logs -s factor-calculation --follow

# Filter for key metrics
railway logs -s factor-calculation --follow | grep -E "(cache_hit_rate|factor_tier[12]_run|latency_p95)"
```

### Option 3: Railway Dashboard

Visit: https://railway.app/project/[your-project-id]/service/factor-calculation

Click "Logs" tab to view in browser.

---

## What to Look For

### 🎯 Critical Metric #1: Cache Hit Rate

**Why it matters:** Proves incremental updates are working (skipping unchanged markets)

**Expected Log:**
```json
{
  "level": "warning",
  "event": "factor_tier2_run",
  "market_count": 11234,
  "factors_stored": 3370,
  "skipped": 7612,
  "failed": 252,
  "cache_hit_rate_pct": 67.8,
  "duration_seconds": 12.3,
  "p95_ms": 42.8
}
```

**Success Criteria:**
- ✅ **Target:** 60-80%
- ⚠️ **Acceptable:** 40-60%
- ❌ **Alert:** <30% (may indicate caching issue)

**Important Notes:**
- **First run will be 0%** (no previous factors to compare against)
- **Second run should show 60-80%** (proves caching works)
- **First Tier 1 run:** Within 15 minutes of service start
- **First Tier 2 run:** Within 60 minutes of service start

---

### 🎯 Critical Metric #2: Tier 2 Duration

**Why it matters:** Shows overall performance improvement (target: 10-15x faster)

**Expected Log:**
```json
{
  "event": "factor_tier2_run",
  "duration_seconds": 12.3,
  "market_count": 11234
}
```

**Success Criteria:**
- ✅ **Excellent:** <10 minutes (600 seconds)
- ✅ **Target:** <15 minutes (900 seconds)
- ⚠️ **Acceptable:** <30 minutes (1800 seconds) - still 2-3x improvement
- ❌ **Alert:** >45 minutes (2700 seconds) - no improvement, possible regression

**Before Phase 4:** 45-90 minutes
**After Phase 4:** 5-15 minutes (expected)

---

### 🎯 Critical Metric #3: Per-Market Latency

**Why it matters:** Validates query merging worked (40% query reduction)

**Expected Log:**
```json
{
  "event": "tier2_calculation_completed",
  "latency_p50_ms": 28.4,
  "latency_p95_ms": 42.8,
  "latency_p99_ms": 87.3,
  "latency_jitter_ms": 15.2
}
```

**Success Criteria:**
- ✅ **Target:** P95 <50ms
- ⚠️ **Acceptable:** P95 <100ms
- ❌ **Alert:** P95 >200ms (regression)

---

### 🎯 Critical Metric #4: Error Rate

**Why it matters:** Ensures optimizations didn't break anything

**Expected Log:**
```json
{
  "event": "factor_tier2_run",
  "failed": 252,
  "market_count": 11234
}
```

**Success Criteria:**
- ✅ **Target:** <1% failures (failed / market_count < 0.01)
- ⚠️ **Acceptable:** <5% failures
- ❌ **Alert:** >10% failures

**Error Rate Calculation:**
```
Error Rate % = (failed_count / market_count) × 100
Example: (252 / 11234) × 100 = 2.24%
```

---

### 🎯 Bonus Metric: Service Startup

**Why it matters:** Confirms Phase 4 parameters are active

**Expected Log:**
```json
{
  "event": "factor_calculation_service_initialized",
  "tier1_max_concurrent": 10,
  "tier2_max_concurrent": 20,
  "incremental_updates": true
}
```

**Success Criteria:**
- ✅ `tier1_max_concurrent: 10` (default)
- ✅ `tier2_max_concurrent: 20` (default)
- ✅ `incremental_updates: true` (feature enabled)

---

## Timeline: What to Expect

### **0-15 Minutes After Deployment**

**Expected:**
- Service restarts and initializes
- First Tier 1 run triggers (top 100 markets, every 15 min)
- Should see:
  ```
  factor_calculation_service_initialized
  tier1_max_concurrent=10
  incremental_updates=True
  ```

**Actions:**
- ✅ Verify service started successfully
- ✅ Check for initialization logs
- ✅ Confirm no startup errors

---

### **15-30 Minutes: First Tier 1 Completion**

**Expected:**
- First Tier 1 run completes (~100 markets)
- **Cache hit rate will be 0%** (first run, no previous factors)
- Duration: ~5-10 minutes expected
- Should see:
  ```json
  {
    "event": "factor_tier1_run",
    "cache_hit_rate_pct": 0.0,
    "market_count": 100,
    "duration_seconds": 8.5
  }
  ```

**Actions:**
- ✅ Verify Tier 1 completes successfully
- ✅ Note duration (baseline for comparison)
- ⚠️ **0% cache hit rate is EXPECTED** on first run

---

### **30-45 Minutes: Second Tier 1 Run (Critical Validation)**

**Expected:**
- Second Tier 1 run completes
- **Cache hit rate should be 30-50%** for high-volume markets (Tier 1 has more frequent updates)
- Duration: ~3-5 minutes expected (faster due to caching)
- Should see:
  ```json
  {
    "event": "factor_tier1_run",
    "cache_hit_rate_pct": 42.5,
    "market_count": 100,
    "skipped": 42,
    "factors_stored": 58,
    "duration_seconds": 4.2
  }
  ```

**Actions:**
- ✅ **CRITICAL:** Verify cache hit rate >30%
- ✅ Verify duration improved (faster than first run)
- ❌ **Alert if:** Cache hit rate still 0% (caching not working)

---

### **60-75 Minutes: First Tier 2 Completion**

**Expected:**
- First Tier 2 run completes (~11,000 markets)
- **Cache hit rate will be 0%** (first run, no previous factors)
- Duration: ~10-20 minutes expected (even without caching, query merging helps)
- Should see:
  ```json
  {
    "event": "factor_tier2_run",
    "cache_hit_rate_pct": 0.0,
    "market_count": 11234,
    "factors_stored": 10982,
    "duration_seconds": 842.3,
    "p95_ms": 48.5
  }
  ```

**Actions:**
- ✅ Verify Tier 2 completes successfully
- ✅ Note duration (baseline for comparison)
- ✅ Check P95 latency (<100ms acceptable on first run)
- ⚠️ **0% cache hit rate is EXPECTED** on first run

---

### **120-135 Minutes: Second Tier 2 Run (Critical Validation)**

**Expected:**
- Second Tier 2 run completes
- **Cache hit rate should be 60-80%** (most low-volume markets unchanged)
- Duration: ~5-10 minutes expected (10-15x faster due to caching + query merging)
- Should see:
  ```json
  {
    "event": "factor_tier2_run",
    "cache_hit_rate_pct": 67.8,
    "market_count": 11234,
    "skipped": 7612,
    "factors_stored": 3370,
    "failed": 252,
    "duration_seconds": 12.3,
    "p95_ms": 42.8
  }
  ```

**Actions:**
- ✅ **CRITICAL:** Verify cache hit rate 60-80%
- ✅ **CRITICAL:** Verify duration <15 min (900 seconds)
- ✅ Verify P95 <50ms
- ✅ Verify error rate <5%
- ❌ **Alert if:** Cache hit rate <40% or duration >30 min

---

## Success Criteria Summary

### ✅ Must Have (Day 1 - First 2 Hours)

- [x] Service starts without errors
- [ ] First Tier 1 run completes (0% cache hit - expected)
- [ ] Second Tier 1 run completes (30-50% cache hit)
- [ ] First Tier 2 run completes (0% cache hit - expected)
- [ ] Second Tier 2 run completes (60-80% cache hit)
- [ ] Tier 2 duration <30 min (at least 2x improvement)
- [ ] Error rate <5%

### ✅ Should Have (Day 1 - First 6 Hours)

- [ ] Cache hit rate stable at 60-80% for Tier 2
- [ ] Tier 2 duration <15 min consistently
- [ ] P95 latency <50ms
- [ ] No connection pool exhaustion
- [ ] No API rate limiting (429 errors)

### ✅ Nice to Have (Week 1)

- [ ] Cache hit rate >70% consistently
- [ ] Tier 2 duration <10 min
- [ ] Ready to increase concurrency to 25-30
- [ ] Factor coverage >95%

---

## Troubleshooting

### Issue: No Logs Appearing

**Symptoms:** Running monitoring commands shows no logs

**Possible Causes:**
1. Service just restarted, first run hasn't happened yet
2. Service crashed on startup
3. Railway CLI not connected to correct project

**Diagnosis:**
```bash
# Check service status
railway status -s factor-calculation

# Check recent deployments
railway deployments -s factor-calculation

# Try web dashboard
open https://railway.app/project/$(railway status --json | jq -r .projectId)/service/factor-calculation
```

**Solution:**
- Wait 15 minutes for first Tier 1 run
- Check Railway dashboard for errors
- Verify service is running (not crashed)

---

### Issue: Cache Hit Rate is 0% After Second Run

**Symptoms:** Second Tier 1 or Tier 2 run still shows `cache_hit_rate_pct: 0.0`

**Possible Causes:**
1. Feature flag accidentally disabled
2. Timestamp comparison logic failing
3. All markets have new data (unlikely)

**Diagnosis:**
```bash
# Check initialization logs
railway logs -s factor-calculation | grep "incremental_updates"

# Should show: incremental_updates=True
```

**Solution:**
If feature flag is disabled, rollback:
```python
# In factor_calculation_service.py
self._enable_incremental_updates = True  # Ensure enabled
```

If feature flag is enabled but cache still 0%, check for:
- Clock skew between services
- Database migration wiped factor timestamps
- Bug in `_needs_recalculation` logic

---

### Issue: Cache Hit Rate is 100%

**Symptoms:** Cache hit rate is 100% for multiple runs

**Possible Causes:**
1. No new OHLCV data being ingested
2. Timestamp comparison logic inverted (bug)
3. Data ingestion service down

**Diagnosis:**
```bash
# Check data ingestion service
railway logs -s data-collection | grep "ohlcv"

# Check orderbook collection
railway logs -s orderbook-collection | tail -20
```

**Solution:**
- Verify data ingestion services are running
- Check for websocket disconnections
- If comparison logic is inverted, fix and redeploy

---

### Issue: Tier 2 Duration Still 45+ Minutes

**Symptoms:** No improvement in Tier 2 runtime

**Possible Causes:**
1. Query merging not deployed (code not active)
2. Incremental updates disabled (all markets calculated)
3. Connection pool exhaustion (waits for connections)
4. API rate limiting (429 errors slowing down)

**Diagnosis:**
```bash
# Check for connection waits
railway logs -s factor-calculation | grep "connection_wait"

# Check for API rate limiting
railway logs -s factor-calculation | grep "429"

# Check cache hit rate
railway logs -s factor-calculation | grep "cache_hit_rate_pct"
```

**Solution:**
- If cache hit rate is 0%, fix incremental updates
- If connection waits, increase DB pool size
- If 429 errors, reduce concurrency
- Verify query merging code is deployed (check git log)

---

### Issue: High Error Rate (>10%)

**Symptoms:** `failed_count` is >10% of `market_count`

**Possible Causes:**
1. Database connection issues
2. API rate limiting
3. Data quality issues (missing markets)
4. Bug in merged query logic

**Diagnosis:**
```bash
# Check error details
railway logs -s factor-calculation | grep -E "(error|failed)" | tail -20

# Look for specific error types
railway logs -s factor-calculation | grep "factor_calculation_failed"
```

**Solution:**
- Review error logs for patterns
- If database errors, check connection pool
- If API errors, check rate limits
- If specific market IDs failing, investigate those markets

---

## Rollback Procedures

### Rollback Option 1: Disable Incremental Updates

**When:** Cache hit rate problematic or causing issues

**Steps:**
```bash
# Edit factor_calculation_service.py
# Change: self._enable_incremental_updates = True
# To:     self._enable_incremental_updates = False

git add src/polytrader/analytics/factors/factor_calculation_service.py
git commit -m "rollback: disable incremental updates"
git push origin main
```

**Impact:** Loses 3x speedup, but system remains functional

---

### Rollback Option 2: Reduce Concurrency

**When:** Connection pool exhaustion or API rate limiting

**Steps:**
```bash
# In Railway dashboard, set environment variable:
FACTOR_TIER2_MAX_CONCURRENT=15

# Restart service
railway restart -s factor-calculation
```

**Impact:** Slower runs, but more stable

---

### Rollback Option 3: Full Revert

**When:** Multiple issues, severe problems

**Steps:**
```bash
git revert ab620f4 b3182d1
git push origin main
```

**Impact:** Loses all Phase 4 improvements, returns to Phase 3 state

---

## Next Steps

### Today (First 2 Hours)

1. ✅ Run monitoring script: `./scripts/monitor_phase4_deployment.sh`
2. ⏳ Wait for first Tier 1 run (~15 min)
3. ⏳ Verify second Tier 1 run shows cache hits (~30 min)
4. ⏳ Wait for first Tier 2 run (~60 min)
5. ⏳ Verify second Tier 2 run shows 60-80% cache hit (~120 min)

### Day 1 (Rest of Today)

1. Monitor every 2 hours for stability
2. Collect baseline metrics (cache hit rate, duration, latency)
3. Verify no errors or crashes
4. Document actual vs expected performance

### Day 2-3

1. Collect 48-hour baseline metrics
2. Calculate average cache hit rate
3. Calculate average Tier 2 duration
4. Verify factor coverage remains >90%
5. Check for connection pool or API issues

### Day 4-7 (Optional Concurrency Increase)

1. If metrics are stable, increase to FACTOR_TIER2_MAX_CONCURRENT=25
2. Monitor for 24 hours
3. If still stable, increase to 30
4. Target: <10 min Tier 2 duration

---

## Monitoring Checklist

### Hourly (First 6 Hours)
- [ ] Check for new Tier 1/Tier 2 runs
- [ ] Verify cache hit rates are as expected
- [ ] Check for errors in logs
- [ ] Verify service is running

### Every 4 Hours (Day 1)
- [ ] Run monitoring script
- [ ] Collect metrics (cache %, duration, P95)
- [ ] Check Railway dashboard for alerts
- [ ] Verify factor coverage

### Daily (Week 1)
- [ ] Review 24-hour average metrics
- [ ] Check for trends (improving/degrading)
- [ ] Verify no resource issues
- [ ] Document observations

---

## Contact & Support

**If you see unexpected behavior:**

1. Run diagnostics: `./scripts/monitor_phase4_deployment.sh`
2. Check Railway dashboard for detailed logs
3. Review [PHASE4_VALIDATION_REPORT.md](PHASE4_VALIDATION_REPORT.md)
4. Review [PHASE4_DEPLOYMENT_GUIDE.md](PHASE4_DEPLOYMENT_GUIDE.md)

**Expected behavior confirmed when:**
- ✅ Cache hit rate: 60-80% (after second run)
- ✅ Tier 2 duration: <15 min
- ✅ P95 latency: <50ms
- ✅ Error rate: <5%
- ✅ No connection issues
- ✅ No API rate limiting

---

## Summary

✅ **Phase 4 deployed successfully**
⏳ **Awaiting first calculation runs** (15-60 minutes)
📊 **Monitor cache hit rate** (most important metric)
🎯 **Target: 10-15x improvement** in Tier 2 runtime

**Key Commands:**
```bash
# Automated monitoring
./scripts/monitor_phase4_deployment.sh

# Real-time monitoring
railway logs -s factor-calculation --follow

# Specific metrics
railway logs -s factor-calculation | grep "cache_hit_rate_pct"
```

**Timeline:**
- 0-15 min: Service initialization
- 15-30 min: First Tier 1 run (0% cache expected)
- 30-45 min: Second Tier 1 run (30-50% cache - validation point)
- 60-75 min: First Tier 2 run (0% cache expected)
- 120-135 min: Second Tier 2 run (60-80% cache - critical validation point)

**Success = Second Tier 2 run shows 60-80% cache hit rate and <15 min duration** 🎯
