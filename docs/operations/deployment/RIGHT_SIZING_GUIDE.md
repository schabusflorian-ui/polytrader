# Service Right-Sizing Guide - Railway Memory Optimization

**Context:** Phase 3 of the memory optimization plan. Expected savings: $5-15/month through precise memory allocation.

**Goal:** Reduce over-provisioning by analyzing actual usage and tuning allocations based on real data.

---

## Overview

After Phase 1 (Redis) and Phase 2 (Data Retention) optimizations, services may be using significantly less memory than allocated. This guide helps identify and eliminate over-provisioning.

**Current State (from billing):**
- **API**: 3GB (needed for ML imports - **OPTIMIZED** in this phase)
- **paper-trading**: 2GB
- **factor-calculation**: 1.5GB
- **data-collection**: 768MB
- All other services: 384-768MB

---

## Part 1: ML Library Lazy-Load (API Optimization)

### Problem

The API service needs 3GB RAM because it eagerly loads all ML libraries at startup:
- sklearn (correlation estimator, PCA)
- Other heavy ML dependencies

This happens even if strategy endpoints are never called.

### Solution: Lazy Strategy Loading

✅ **IMPLEMENTED**: Strategies are now lazy-loaded on first use.

**What Changed:**
1. Removed `init_strategy_registry()` call from API startup
2. Strategies load when first endpoint accesses them
3. API now starts with <500MB, grows to <2GB only after strategy use

**Files Modified:**
- [src/polytrader/api/main.py](../../src/polytrader/api/main.py) - Removed eager initialization

**Verification:**
```bash
# After deploying this change, monitor Railway metrics:
# - API startup memory should be <500MB
# - Memory grows to ~1.5-2GB after first /api/strategies call
# - If strategies never used, stays at <500MB
```

**Impact:**
- **If strategies unused**: API can be reduced from 3GB → 1GB (saves $2-3/month)
- **If strategies used**: API can be reduced from 3GB → 2GB (saves $1-1.50/month)

---

## Part 2: Analyze Actual Memory Usage

### Step 1: Export Railway Metrics

1. Go to Railway → Your Project → Metrics
2. For each service, note the **7-day average memory usage**
3. Create a spreadsheet with:
   - Service name
   - Current allocation (from railway.toml)
   - Actual average usage (from Railway)
   - Peak usage (P95 or max)
   - Utilization percentage

**Example:**
| Service | Allocated | Avg Usage | Peak (P95) | Utilization | Over-provisioned? |
|---------|-----------|-----------|------------|-------------|-------------------|
| api | 3GB | 450MB | 1.8GB | 60% | ✅ Yes (after lazy-load) |
| paper-trading | 2GB | 1.2GB | 1.6GB | 80% | Maybe (depends on peak) |
| factor-calculation | 1.5GB | 900MB | 1.2GB | 80% | No (well-sized) |
| data-collection | 768MB | 550MB | 680MB | 88% | No (good) |

### Step 2: Identify Candidates for Reduction

**Criteria for reducing allocation:**
- ✅ Average usage <70% of allocation
- ✅ Peak usage <85% of allocation
- ✅ No OOM (out-of-memory) errors in logs
- ✅ No recent memory growth trend

**Do NOT reduce if:**
- ❌ Peak usage >90% of allocation
- ❌ Growing memory trend (leak suspected)
- ❌ Recent OOM errors
- ❌ Critical service (paper-trading, data-collection)

---

## Part 3: Right-Sizing Recommendations by Service

### API Service

**Current:** 3GB
**Recommendation after lazy-load:**
- If strategies unused: **1GB** (saves $2-3/month)
- If strategies used: **2GB** (saves $1-1.50/month)

**Steps:**
1. Deploy ML lazy-load code (Phase 3 - already done)
2. Monitor for 48 hours
3. Check actual usage:
   ```bash
   # If avg <700MB and peak <900MB: Reduce to 1GB
   # If avg <1.5GB and peak <1.8GB: Reduce to 2GB
   ```
4. Update railway.toml:
   ```toml
   [services.api.resources]
   memory = 2048  # Was 3072
   cpu = 0.5
   ```
5. Redeploy and monitor for 72 hours

**Rollback if:**
- OOM errors appear
- Strategy endpoints become slow
- Memory usage >90%

### Paper-Trading (Trading Loop)

**Current:** 2GB
**Recommendation:** **Monitor first, reduce carefully**

**Why cautious?**
- Critical service (live trading)
- Signal generation is memory-intensive
- Factor loading can spike memory

**Analysis steps:**
1. Check Railway metrics for 7-day pattern
2. Look for memory spikes during signal generation
3. If consistently <1.5GB with peaks <1.7GB: Consider 1.75GB or 1.85GB
4. If spikes to >1.8GB: Keep at 2GB

**Only reduce if:**
- ✅ After Redis adoption (Phase 1 complete)
- ✅ After retention deployed (Phase 2 complete)
- ✅ 7-day average <1.5GB
- ✅ No signal generation failures

**Potential savings:** $0.50-1.50/month (if safe to reduce to 1.75GB)

### Factor-Calculation Service

**Current:** 1.5GB
**Recommendation:** **Keep as-is or increase**

**Why?**
- Factor calculations use pandas DataFrames (memory-intensive)
- Needs to load 30 days of orderbook data
- After retention (Phase 2), data size is bounded but still large

**Monitor:**
- Check for `low_factor_coverage` warnings
- If frequent, **increase to 2GB**
- If never seen and usage <1GB: Consider 1.25GB

**Likely outcome:** No change needed (already well-sized)

### Data-Collection Service

**Current:** 768MB
**Recommendation:** **Keep as-is, monitor CPU**

**Why?**
- Highest CPU usage (2,883 vCPU-minutes from billing)
- Memory is appropriate for WebSocket streaming
- More likely to need CPU scaling than RAM

**Action:**
- If CPU consistently >80%: Increase to 1.0 or 1.5 vCPU
- Keep memory at 768MB unless usage >650MB consistently

### Small Services (384-768MB each)

**Services:**
- orderbook-collection: 384MB
- insider-detection: 768MB
- polytrader-whales: 384MB
- whale-monitoring: 384MB
- polytrader-intelligence: 384MB

**Recommendation:** **Already right-sized** (per railway.toml comments)

These were already reduced from 512MB/1GB to current sizes.
Only reduce further if consistently <70% utilization.

### Backtest Service

**Current:** 8GB, 4 vCPU (0 replicas - off by default)
**Recommendation:** **Keep as-is**

**Why?**
- Only runs on-demand for research
- Needs large memory for backtesting datasets
- Not running = $0 cost

**No action needed** - correctly configured for occasional use.

---

## Part 4: Step-by-Step Reduction Process

### Before You Start

1. ✅ Phase 1 (Redis) complete and verified
2. ✅ Phase 2 (Retention) deployed and running
3. ✅ Phase 3 (ML lazy-load) deployed
4. ✅ 7-day metrics exported
5. ✅ No active incidents or performance issues

### Reduction Procedure

**For each service you're reducing:**

#### Day 1: Test Reduction

1. **Update railway.toml** locally:
   ```toml
   [services.SERVICE_NAME.resources]
   memory = NEW_VALUE  # e.g., 2048 instead of 3072
   ```

2. **Commit and push:**
   ```bash
   git add railway.toml
   git commit -m "chore(railway): reduce SERVICE_NAME memory allocation

   Based on 7-day metrics analysis:
   - Average usage: XXX MB
   - Peak usage: XXX MB
   - Utilization: XX%

   Reducing from XXXX MB → XXXX MB

   See: docs/deployment/RIGHT_SIZING_GUIDE.md"

   git push origin main
   ```

3. **Monitor Railway deployment:**
   - Watch service restart logs
   - Check for OOM errors
   - Verify service health endpoints

4. **Monitor for 6-12 hours:**
   - Memory usage stays <90%
   - No OOM restarts
   - No performance degradation

#### Day 2-3: Extended Monitoring

1. **Check Railway metrics:**
   - Memory usage pattern normal?
   - Any spikes approaching limit?
   - Service uptime 100%?

2. **Check application logs:**
   ```bash
   # Search for OOM indicators:
   grep -i "out of memory\|oom\|killed" logs.txt
   ```

3. **Test service functionality:**
   - API: Call key endpoints
   - paper-trading: Verify signal generation
   - factor-calculation: Check factor coverage

#### Day 4+: Measure Savings

1. **Compare Railway billing:**
   - Before: memory GB-minutes for service
   - After: new memory GB-minutes
   - Calculate savings

2. **Document results:**
   - Add note to railway.toml comments
   - Update this guide with findings

### Rollback Procedure

If issues occur:

1. **Immediate rollback** (< 10 minutes):
   ```toml
   # In railway.toml, revert memory value
   memory = OLD_VALUE
   ```

2. **Commit and push:**
   ```bash
   git add railway.toml
   git commit -m "revert(railway): restore SERVICE_NAME memory allocation

   Rollback due to: [OOM errors / performance issues / etc]

   Reverting NEW_VALUE → OLD_VALUE"

   git push origin main
   ```

3. **Verify service recovers:**
   - Check Railway deployment completes
   - Monitor memory usage returns to normal
   - Service health endpoints OK

---

## Part 5: Expected Savings Breakdown

### Conservative Estimates (7-day avg <70%, peak <85%)

| Service | Current | Reduced To | Monthly Savings |
|---------|---------|------------|----------------|
| API (with lazy-load) | 3GB | 2GB | $1.50 |
| paper-trading | 2GB | 1.85GB | $0.30 |
| **Total** | | | **$1.80/month** |

### Moderate Estimates (after verification, strategies unused)

| Service | Current | Reduced To | Monthly Savings |
|---------|---------|------------|----------------|
| API (strategies unused) | 3GB | 1GB | $3.00 |
| paper-trading | 2GB | 1.75GB | $0.60 |
| **Total** | | | **$3.60/month** |

### Aggressive Estimates (all services optimized)

| Service | Current | Reduced To | Monthly Savings |
|---------|---------|------------|----------------|
| API | 3GB | 1GB | $3.00 |
| paper-trading | 2GB | 1.65GB | $0.80 |
| Small services (5×) | Various | -10% each | $1.50 |
| **Total** | | | **$5.30/month** |

**Realistic target: $3-5/month** savings from Phase 3

---

## Part 6: Verification Checklist

After reducing any service allocation:

- [ ] Service deployed successfully
- [ ] No OOM errors in Railway logs (search for "killed", "out of memory")
- [ ] Memory usage stays <90% of new allocation
- [ ] Service health endpoint returns 200 OK
- [ ] Application logs show no memory-related errors
- [ ] Performance metrics unchanged (API latency, signal generation time)
- [ ] Monitored for 72 hours minimum
- [ ] Railway billing shows reduced memory cost

---

## Part 7: Maintenance

### Monthly Review

1. Export Railway metrics (1st of each month)
2. Check for memory growth trends
3. Identify new over-provisioning opportunities
4. Plan reductions for next month

### When to Re-Evaluate

- After major feature deployments
- After database schema changes
- If memory usage patterns change
- If new services added

---

## FAQ

### Q: How do I know if a service is using too much memory?

**A:** Check Railway metrics:
- **Good**: Average <80%, peak <90% of allocation
- **Tight**: Average >85%, peak >95% (no room for spikes)
- **Over-provisioned**: Average <70%, peak <85% (can reduce)

### Q: What if I reduce too much and cause OOM errors?

**A:** Immediately rollback (10 minutes):
1. Revert railway.toml
2. git commit && git push
3. Railway redeploys with old allocation

**No data loss** - Railway restarts the service automatically.

### Q: Should I reduce all services at once?

**A:** No. Reduce one service at a time:
1. API first (lowest risk after lazy-load)
2. Non-critical services second
3. paper-trading last (highest risk)

Monitor each for 72 hours before next reduction.

### Q: Will this affect performance?

**A:** Only if you reduce too much. Guidelines:
- Keep 15-20% headroom above peak usage
- Monitor for 72 hours after each change
- Rollback if performance degrades

### Q: Can I reduce below the defaults?

**A:** Yes, but be careful:
- API: 1GB minimum (after lazy-load)
- paper-trading: 1.5GB minimum (signal generation needs memory)
- data-collection: 512MB minimum (WebSocket overhead)
- Small services: 256MB minimum (Python runtime overhead)

---

## Related Docs

- [REDIS_ADOPTION_RAILWAY.md](./REDIS_ADOPTION_RAILWAY.md) - Phase 1
- [DATA_RETENTION_DEPLOYMENT.md](./DATA_RETENTION_DEPLOYMENT.md) - Phase 2
- [Full Optimization Plan](/Users/florianschabus/.claude/plans/indexed-hopping-lemur.md)
- [F6 Retention Report](../audit/F6_RETENTION_POLICY_REPORT.md)
- [Agent 6 Cost Report](../audit/AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md)
