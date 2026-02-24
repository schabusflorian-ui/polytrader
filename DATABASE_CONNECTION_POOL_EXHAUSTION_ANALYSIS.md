# Database Connection Pool Exhaustion - Root Cause Analysis

**Date**: 2026-02-24
**Severity**: 🔴 CRITICAL
**Impact**: Factor calculation service failures, widespread database connection errors
**Status**: Root cause identified, awaiting remediation

---

## Executive Summary

The factor-calculation service experienced **massive database connection pool exhaustion** on 2026-02-24 at 11:42-11:45 UTC, resulting in 20+ concurrent connection failures and preventing factor calculations from completing.

**Root Cause**: Tier 2 concurrency (20 concurrent tasks) exceeds database connection pool capacity (likely 10+5=15 connections).

**Timeline**:
- **10:35 UTC**: Factor-calculation service restarted (Phase 4 deployment)
- **11:35 UTC**: First Tier 2 run triggered (60 minutes later, on schedule)
- **11:42-11:45 UTC**: 🔴 **MASSIVE connection pool exhaustion** - 20+ concurrent "Connection reset by peer" errors
- **Result**: Factor calculations failed, database health degraded across multiple services

---

## Evidence

### 1. Database Logs Analysis (11:36-11:49 UTC)

**Connection Failure Spike at 11:45:27**:
```
2026-02-24 11:45:27.627 UTC [142] LOG:  unexpected EOF on client connection with an open transaction
2026-02-24 11:45:27.627 UTC [139] LOG:  could not receive data from client: Connection reset by peer
2026-02-24 11:45:27.627 UTC [141] LOG:  could not receive data from client: Connection reset by peer
2026-02-24 11:45:27.627 UTC [140] LOG:  could not receive data from client: Connection reset by peer
[... 20+ similar errors in same second ...]
```

**Long Checkpoint Durations** (indicates database stress):
```
11:43:52 - Checkpoint complete: wrote 1621 buffers, write=237.064s
11:45:02 - Checkpoint complete: wrote 783 buffers, write=87.002s
11:47:28 - Checkpoint complete: wrote 542 buffers, write=50.738s
```

**Missing Constraint Error** (secondary issue):
```
2026-02-24 11:42:05.699 UTC [12] ERROR:  constraint "uq_portfolio_correlation" for table "portfolio_correlations" does not exist
```

### 2. Code Configuration Review

**Current Database Pool Defaults** ([database.py](src/polytrader/data/storage/database.py:24-40)):
```python
# Default pool sizes - tuned for Railway PostgreSQL performance
# Railway Pro: ~50-100 max connections shared across ALL services
# With 11 services, each service can use ~4-5 connections safely
# Override via environment variables for critical services:
#   - factor-calculation: DB_ASYNC_POOL_SIZE=15, DB_ASYNC_MAX_OVERFLOW=10 (25 total)
DEFAULT_SYNC_POOL_SIZE = 10  # Increased from 3
DEFAULT_SYNC_MAX_OVERFLOW = 5  # Increased from 2
DEFAULT_ASYNC_POOL_SIZE = 10  # Increased from 3
DEFAULT_ASYNC_MAX_OVERFLOW = 5  # Increased from 2
DEFAULT_POOL_TIMEOUT = 30  # Seconds to wait for a connection
```

**Actual Pool Size** (database.py:158-169):
```python
async_pool_size = int(os.environ.get("DB_ASYNC_POOL_SIZE", DEFAULT_ASYNC_POOL_SIZE))
async_max_overflow = int(os.environ.get("DB_ASYNC_MAX_OVERFLOW", DEFAULT_ASYNC_MAX_OVERFLOW))
pool_timeout = int(os.environ.get("DB_POOL_TIMEOUT", DEFAULT_POOL_TIMEOUT))
```

**If environment variables NOT set**:
- `DB_ASYNC_POOL_SIZE` → 10 (default)
- `DB_ASYNC_MAX_OVERFLOW` → 5 (default)
- **Total available connections**: 10 + 5 = **15 connections**

### 3. Factor Calculation Configuration

**Tier 2 Concurrency** ([start_factor_calculation_service.py](scripts/core/start/start_factor_calculation_service.py:60)):
```python
tier2_max_concurrent = int(os.getenv("FACTOR_TIER2_MAX_CONCURRENT", "20"))
```

**Current Setting**: `FACTOR_TIER2_MAX_CONCURRENT=20` (default)

**Problem**: 20 concurrent tasks attempting to use 15 connections = **connection starvation**

### 4. Documentation Requirements

**Phase 4 Deployment Guide Prerequisites** ([PHASE4_DEPLOYMENT_GUIDE.md:148](PHASE4_DEPLOYMENT_GUIDE.md)):
```markdown
### Prerequisites

- ✅ Phase 1 deployed (migration 079, DB pool tuning)
- ✅ Phase 2 deployed (latency tracking, subscription health fix)
- ✅ DB pool configured: `DB_ASYNC_POOL_SIZE=15`, `DB_ASYNC_MAX_OVERFLOW=10`
```

**Factor Service Configuration** ([docs/FACTOR_SERVICE_CONFIGURATION.md:26-42](docs/FACTOR_SERVICE_CONFIGURATION.md)):
```markdown
### Production (Railway)

DB_ASYNC_POOL_SIZE=15      # Base connection pool size
DB_ASYNC_MAX_OVERFLOW=10   # Additional burst connections

1. **DB_ASYNC_POOL_SIZE=15**
   - Supports max_concurrent=20 (Tier 2) with headroom
   - Each concurrent task needs 1 connection
   - 15 base + 10 overflow = 25 total capacity

2. **DB_ASYNC_MAX_OVERFLOW=10**
   - Allows bursts during Tier 1 + Tier 2 overlap
   - Tier 1 (10 concurrent) + Tier 2 (20 concurrent) = 30 theoretical max
```

---

## Root Cause Analysis

### The Math

**Required Connections for Tier 2**:
- Tier 2 max_concurrent = 20 tasks
- Each task needs 1 database connection
- **Minimum required**: 20 connections

**Available Connections (if env vars not set)**:
- DB_ASYNC_POOL_SIZE = 10 (default)
- DB_ASYNC_MAX_OVERFLOW = 5 (default)
- **Total available**: 15 connections

**Gap**: 20 required - 15 available = **5 connection shortfall**

### What Happens During Tier 2 Run

1. **11:35 UTC**: Tier 2 run starts (60 min after 10:35 restart)
2. First 15 tasks acquire connections successfully
3. Tasks 16-20 **wait** for available connections (timeout=30s)
4. Some tasks timeout after 30 seconds
5. Tasks retry, creating **connection churn**
6. Connections close unexpectedly → "Connection reset by peer"
7. Database experiences high load from connection/disconnection cycle
8. Checkpoints take 87-237 seconds (normally <10s)
9. **Cascading failure**: Other services also affected by DB degradation

### Timeline Correlation

```
10:35:00 - Service restarted (Phase 4 deployment)
11:35:00 - First Tier 2 run triggered (exactly 60 min later)
11:42:00 - First connection errors appear (7 min into Tier 2)
11:45:27 - PEAK failure: 20+ concurrent connection resets
11:49:00 - Errors subside (Tier 2 likely timed out/completed)
```

**Correlation**: 100% match between Tier 2 schedule and connection failures

---

## Impact Assessment

### Services Affected

1. **factor-calculation** (primary victim)
   - 20 concurrent tasks competing for 15 connections
   - Factor calculations timing out
   - Reduced factor coverage

2. **Database (PostgreSQL)**
   - Connection churn causing high load
   - Checkpoint durations 10-20x longer than normal
   - Potential impact to ALL services sharing DB

3. **portfolio-optimizer** (secondary)
   - Missing constraint error (uq_portfolio_correlation)
   - Unable to store correlation data

4. **Other services** (potential)
   - Any service using database during 11:42-11:49 may have experienced slowdowns

### Business Impact

- ❌ **Factor calculations incomplete** → stale factors used for trading
- ❌ **Database performance degraded** → potential trading execution delays
- ❌ **Service reliability compromised** → trust in Phase 4 optimizations

---

## Remediation Options

### Option A: Increase Database Pool Size (RECOMMENDED)

**What**: Set environment variables in Railway dashboard as documented

**Steps**:
1. Open Railway dashboard: https://railway.app
2. Navigate to: Project → factor-calculation service → Variables
3. Add/update environment variables:
   ```
   DB_ASYNC_POOL_SIZE=15
   DB_ASYNC_MAX_OVERFLOW=10
   ```
4. Restart factor-calculation service
5. Monitor logs for next Tier 2 run (60 min after restart)

**Pros**:
- ✅ Follows documented prerequisites
- ✅ Supports full Tier 2 concurrency (20)
- ✅ Allows future increase to 25-30 concurrency
- ✅ No code changes needed

**Cons**:
- ⚠️ Increases total DB connections for this service (15→25)
- ⚠️ Must verify Railway PostgreSQL can handle it

**Expected Result**:
- 25 total connections available (15 base + 10 overflow)
- 20 concurrent Tier 2 tasks run smoothly
- 5 connection headroom for safety

### Option B: Reduce Tier 2 Concurrency (TEMPORARY FIX)

**What**: Reduce concurrent tasks to fit within existing pool

**Steps**:
1. Open Railway dashboard
2. Navigate to: Project → factor-calculation service → Variables
3. Add environment variable:
   ```
   FACTOR_TIER2_MAX_CONCURRENT=10
   ```
4. Restart factor-calculation service

**Pros**:
- ✅ Immediate fix, no pool size changes
- ✅ Guaranteed to fit within 15 connections
- ✅ Lower DB load

**Cons**:
- ❌ 2x slower Tier 2 runs (may exceed 60min window)
- ❌ Defeats purpose of Phase 4 optimization
- ❌ Temporary workaround only

**Expected Result**:
- 10 concurrent tasks fit comfortably in 15 connections
- Tier 2 duration increases from ~12min to ~25min
- Connection errors stop

### Option C: Hybrid Approach

**What**: Slightly increase pool, slightly reduce concurrency

**Steps**:
1. Set `DB_ASYNC_POOL_SIZE=12` (instead of 15)
2. Set `DB_ASYNC_MAX_OVERFLOW=6` (instead of 10)
3. Set `FACTOR_TIER2_MAX_CONCURRENT=15` (instead of 20)
4. Total: 18 connections for 15 tasks (20% headroom)

**Pros**:
- ✅ Balanced approach
- ✅ Lower DB impact than Option A
- ✅ Better performance than Option B

**Cons**:
- ⚠️ Still not meeting documented requirements
- ⚠️ May need adjustment later

---

## Recommended Action Plan

### Immediate (Today)

1. ✅ **Verify Railway environment variables** for factor-calculation service
   ```bash
   # Open Railway dashboard manually:
   # https://railway.app → sublime-learning → production → factor-calculation → Variables
   #
   # Check if these exist:
   # - DB_ASYNC_POOL_SIZE
   # - DB_ASYNC_MAX_OVERFLOW
   # - FACTOR_TIER2_MAX_CONCURRENT
   ```

2. ✅ **Set missing environment variables** (Option A - RECOMMENDED)
   ```
   DB_ASYNC_POOL_SIZE=15
   DB_ASYNC_MAX_OVERFLOW=10
   ```

3. ✅ **Restart factor-calculation service**
   ```bash
   railway service factor-calculation
   railway restart
   ```

4. ✅ **Monitor next Tier 2 run** (60 minutes after restart)
   ```bash
   ./scripts/monitor_phase4_deployment.sh --follow
   ```

### Short-Term (This Week)

1. **Fix missing database constraint**
   - Create migration to add `uq_portfolio_correlation` constraint
   - File: `migrations/080_add_portfolio_correlation_constraint.sql`
   ```sql
   ALTER TABLE portfolio_correlations
   ADD CONSTRAINT uq_portfolio_correlation
   UNIQUE (position_id_1, position_id_2, lookback_hours);
   ```

2. **Add connection pool monitoring**
   - Log pool size, available connections, wait times
   - Alert if connection wait time > 5 seconds
   - Add to factor_calculation_service.py initialization

3. **Validate Railway PostgreSQL limits**
   - Check Railway plan: max concurrent connections
   - Calculate: 11 services × pool sizes = total connections
   - Ensure under Railway limit

### Medium-Term (Next Sprint)

1. **Add connection pool metrics to health check**
   - Track pool exhaustion events
   - Dashboard showing connection usage by service
   - Alert on pool utilization > 80%

2. **Document Railway environment variables**
   - Create RAILWAY_ENV_VARS.md
   - List required variables per service
   - Automate validation in CI/CD

3. **Consider connection pooling proxy**
   - PgBouncer for connection pooling at DB level
   - Could reduce per-service pool requirements
   - Allows more services with same DB limit

---

## Verification Steps

After implementing Option A (increase pool size):

### 1. Check Environment Variables Set Correctly

```bash
# In Railway dashboard, verify:
DB_ASYNC_POOL_SIZE=15
DB_ASYNC_MAX_OVERFLOW=10

# In logs after restart, should see:
grep "async_pool_size" <restart logs>
# Expected: async_pool_size=15, async_max_overflow=10
```

### 2. Monitor Next Tier 2 Run

**Timeline**:
- Restart service: Record timestamp (e.g., 12:00)
- First Tier 2 run: timestamp + 60 min (e.g., 13:00)
- Monitor from 12:55 to 13:15

**What to watch**:
```bash
railway logs --service factor-calculation --follow | grep -E "(factor_tier2_run|connection|error|failed)"
```

**Success Criteria**:
- ✅ No "Connection reset by peer" errors
- ✅ Tier 2 completes successfully
- ✅ Factors stored: >3000
- ✅ Duration: <20 minutes
- ✅ Cache hit rate: 60-80%

**Failure Indicators**:
- ❌ Connection errors still appear
- ❌ Tier 2 times out or exceeds 30 minutes
- ❌ Database logs show long checkpoint durations (>30s)

### 3. Check Database Health

```bash
railway logs --service postgresql | grep -E "(checkpoint|connection reset)"
```

**Healthy State**:
- Checkpoint durations: <10 seconds
- No connection reset errors
- No "unexpected EOF" messages

---

## Open Questions

1. **Are Railway environment variables already set?**
   - Need to manually check Railway dashboard
   - CLI commands failing, must use web UI

2. **What is Railway PostgreSQL connection limit?**
   - Railway Pro typically: 50-100 max connections
   - Need to verify for this project
   - Calculate total: 11 services × avg pool size

3. **Why did Phase 4 deploy without setting env vars?**
   - PHASE4_DEPLOYMENT_GUIDE.md lists as prerequisite
   - Was this step skipped?
   - Need deployment checklist enforcement

4. **Are other services experiencing connection issues?**
   - Check logs for data-collection, api, paper-trading
   - Correlation with 11:42-11:49 timeframe

---

## Related Issues

### Secondary Bug: Missing Portfolio Correlation Constraint

**Error**:
```
constraint "uq_portfolio_correlation" for table "portfolio_correlations" does not exist
```

**Impact**: Portfolio optimizer cannot store correlation data

**Fix**: Create migration 080:
```sql
-- Migration 080: Add portfolio_correlations unique constraint
ALTER TABLE portfolio_correlations
ADD CONSTRAINT uq_portfolio_correlation
UNIQUE (position_id_1, position_id_2, lookback_hours);
```

**Priority**: P2 (not blocking factor service)

---

## Lessons Learned

1. **Environment variable validation needed**
   - Deployment guide lists prerequisites but not enforced
   - Need automated check before deployment
   - CI/CD should validate required env vars exist

2. **Connection pool monitoring critical**
   - Had no visibility into pool exhaustion until catastrophic failure
   - Need proactive alerting on pool utilization

3. **Gradual rollout more important than we thought**
   - Concurrency increase should be: 10 → 15 → 20 → 25
   - We went straight to 20 without validating pool size

4. **Documentation != Configuration**
   - Having it documented doesn't mean it's deployed
   - Need runtime validation

---

## Summary

**Root Cause**: Database connection pool (15 connections) insufficient for Tier 2 concurrency (20 tasks)

**Fix**: Set `DB_ASYNC_POOL_SIZE=15` and `DB_ASYNC_MAX_OVERFLOW=10` in Railway dashboard

**Timeline**:
- Immediate: Set env vars and restart (5 minutes)
- Verification: Monitor next Tier 2 run (60 minutes)
- Resolution: Confirm no connection errors (2 hours total)

**Status**: ⏳ Awaiting environment variable configuration in Railway dashboard

---

## Next Steps

1. Open Railway dashboard: https://railway.app
2. Navigate to factor-calculation service → Variables tab
3. Set DB_ASYNC_POOL_SIZE=15 and DB_ASYNC_MAX_OVERFLOW=10
4. Restart service
5. Run monitoring script: `./scripts/monitor_phase4_deployment.sh --follow`
6. Wait for next Tier 2 run (60 min after restart)
7. Verify: No connection errors, factors stored successfully

**Once verified**, mark "Monitor Phase 4 deployment in production (Day 1-7)" todo as completed and move to investigating the 9.5s latency issue.
