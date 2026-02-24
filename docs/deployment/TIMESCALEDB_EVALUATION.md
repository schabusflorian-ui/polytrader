# TimescaleDB Evaluation and Decision Guide

**Context:** Phase 4 of the memory optimization plan. Optional $5-10/month additional savings if TimescaleDB is available.

**Purpose:** Evaluate whether to enable TimescaleDB for automatic retention and compression, or continue with application-level retention.

---

## Overview

TimescaleDB is a PostgreSQL extension that provides:
1. **Automatic compression** - ~90% space savings for data >7 days old
2. **Automatic retention policies** - No application code needed
3. **Better query performance** - For time-series data

**Trade-offs:**
- ✅ Simpler: No application-level retention code needed
- ✅ More efficient: Compression saves significant space
- ❌ Requires Railway support (not available by default)
- ❌ Migration complexity (if enabling on existing data)

---

## Decision Matrix

### Scenario A: TimescaleDB Available on Railway

**If Railway supports TimescaleDB (check with support):**

✅ **Recommendation: Enable TimescaleDB**

**Benefits:**
- Automatic compression (~90% space savings)
- Automatic retention (migration 014 works)
- No application code to maintain
- Better time-series query performance

**Estimated additional savings:** $5-10/month (vs app-level retention)

**See:** Section 2 below for enablement procedure

### Scenario B: TimescaleDB Not Available

**If Railway doesn't support TimescaleDB:**

✅ **Recommendation: Continue with Application-Level Retention**

**Why:**
- Phase 2 already implemented app-level retention
- Works without TimescaleDB
- Provides same data cleanup benefits
- No migration needed

**Estimated savings:** Already captured in Phase 2 ($20-30/month)

**See:** Section 3 below for ongoing maintenance

---

## Section 1: Check TimescaleDB Availability

### Option A: Contact Railway Support

1. Open Railway dashboard → Help & Support
2. Ask: "Does Railway Postgres support the TimescaleDB extension?"
3. If yes: Ask for enablement instructions
4. If no: Confirm current Postgres version and whether planned

**Example support message:**
```
Hi Railway team,

I'm using Postgres on Railway and would like to enable the TimescaleDB
extension for time-series data optimization.

Questions:
1. Is TimescaleDB available on Railway Postgres?
2. If yes, how do I enable it for my project?
3. If no, is this feature planned? Any timeline?

Project ID: [your project ID]

Thanks!
```

### Option B: Check Database Extensions

1. Connect to Railway Postgres via psql or Railway dashboard
2. Run this query:
   ```sql
   SELECT * FROM pg_available_extensions WHERE name = 'timescaledb';
   ```

3. Interpret results:
   - **Row returned**: TimescaleDB available (may need to enable)
   - **No rows**: TimescaleDB not available on this Postgres instance

4. If available, check if enabled:
   ```sql
   SELECT * FROM pg_extension WHERE extname = 'timescaledb';
   ```

   - **Row returned**: Already enabled!
   - **No rows**: Available but not enabled

---

## Section 2: Enable TimescaleDB (If Available)

**Prerequisites:**
- ✅ TimescaleDB available on Railway
- ✅ Phase 2 (app-level retention) already deployed
- ✅ Database backups are current

### Step 1: Enable Extension

```sql
-- Connect to your database
\c your_database_name

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;

-- Verify
SELECT * FROM pg_extension WHERE extname = 'timescaledb';
```

**Expected output:**
```
 oid  | extname     | extowner | extnamespace | extrelocatable | extversion | extconfig | extcondition
------+-------------+----------+--------------+----------------+------------+-----------+--------------
 12345| timescaledb | 10       | 2200         | f              | 2.10.0     |           |
```

### Step 2: Run Migration 004 (Hypertables)

**File:** [migrations/004_timescaledb_hypertables.sql](../../migrations/004_timescaledb_hypertables.sql)

```bash
# Apply migration
psql $DATABASE_URL -f migrations/004_timescaledb_hypertables.sql
```

**What it does:**
- Converts `orderbook_snapshots`, `ohlcv_bars`, `trades` to hypertables
- Partitions data by time (automatic)
- Enables compression policies (data >7 days)

**Expected logs:**
```
CREATE HYPERTABLE successful for orderbook_snapshots
CREATE HYPERTABLE successful for ohlcv_bars
CREATE HYPERTABLE successful for trades
Compression policy added for orderbook_snapshots
Compression policy added for ohlcv_bars
Compression policy added for trades
```

### Step 3: Run Migration 014 (Retention Policies)

**File:** [migrations/014_add_retention_policies.sql](../../migrations/014_add_retention_policies.sql)

```bash
# Apply migration
psql $DATABASE_URL -f migrations/014_add_retention_policies.sql
```

**What it does:**
- Adds automatic retention policies:
  - orderbook_snapshots: 1 year
  - ohlcv_bars: 2 years
  - trades: 2 years

**Expected logs:**
```
Retention policy added for orderbook_snapshots (interval: 1 year)
Retention policy added for ohlcv_bars (interval: 2 years)
Retention policy added for trades (interval: 2 years)
```

### Step 4: Verify Policies are Active

```sql
-- Check retention policies
SELECT * FROM timescaledb_information.jobs
WHERE job_type = 'retention';

-- Expected output:
--  job_id | application_name | hypertable_name        | config
-- --------+------------------+------------------------+--------
--    1001 | Retention Policy | orderbook_snapshots    | {"drop_after":"365 days"}
--    1002 | Retention Policy | ohlcv_bars             | {"drop_after":"730 days"}
--    1003 | Retention Policy | trades                 | {"drop_after":"730 days"}

-- Check compression policies
SELECT * FROM timescaledb_information.jobs
WHERE job_type = 'compression';

-- Expected: 3 compression jobs (one per hypertable)
```

### Step 5: Disable Application-Level Retention (Optional)

Since TimescaleDB now handles retention automatically, you can disable the application-level retention:

```python
# In trading_loop.py, comment out retention tasks:
# self.scheduler.add_periodic_task(
#     task_id="retention_cleanup_all",
#     func=self.retention_tasks.cleanup_all_task,
#     interval_seconds=86400,
# )
```

**Or keep both:**
- TimescaleDB runs continuously (more efficient)
- App-level runs daily as backup
- No conflict - app-level finds nothing to delete

**Recommendation:** Keep app-level retention for first 30 days, then disable if TimescaleDB working well.

### Step 6: Monitor Compression Effectiveness

After 7 days (when compression policy kicks in):

```sql
-- Check compression ratio
SELECT
  hypertable_name,
  total_chunks,
  number_compressed_chunks,
  before_compression_total_bytes / (1024*1024*1024) AS before_gb,
  after_compression_total_bytes / (1024*1024*1024) AS after_gb,
  100 - (100 * after_compression_total_bytes::numeric / before_compression_total_bytes::numeric) AS compression_pct
FROM timescaledb_information.compression_settings
JOIN timescaledb_information.hypertables USING (hypertable_name);

-- Expected compression: 80-95% for orderbook_snapshots
```

---

## Section 3: Continue with App-Level Retention (If TimescaleDB Unavailable)

**If TimescaleDB is not available on Railway:**

✅ **You're already done!** Phase 2 implemented application-level retention.

### What You Have

✅ Retention manager in [src/polytrader/data/storage/retention_manager.py](../../src/polytrader/data/storage/retention_manager.py)
✅ Scheduled tasks run daily at 3 AM UTC
✅ Configurable retention periods:
  - orderbook_snapshots: 30 days
  - ohlcv_bars: 1 year
  - trades: 2 years

### Ongoing Maintenance

1. **Monitor retention logs** (daily):
   ```bash
   # Look for these in Railway logs:
   retention_cleanup_all_task_completed
   ```

2. **Adjust retention periods** if needed:
   ```bash
   # In Railway dashboard, set environment variables:
   ORDERBOOK_RETENTION_DAYS=60  # Increase to 60 days
   OHLCV_RETENTION_DAYS=730     # Keep 2 years
   ```

3. **Monthly row count check:**
   ```sql
   SELECT
     'orderbook_snapshots' as table,
     count(*) as total_rows,
     count(*) FILTER (WHERE timestamp > NOW() - INTERVAL '30 days') as recent_rows
   FROM orderbook_snapshots;
   ```

   **Expected:** total_rows ≈ 17M (30 days × 576k/day)

### Future Re-Evaluation

Check with Railway support every 6-12 months:
- TimescaleDB support status
- New Postgres features
- Alternative compression options

---

## Section 4: Cost Impact Comparison

### Scenario A: With TimescaleDB

| Component | Without Retention | With App Retention | With TimescaleDB | TimescaleDB Advantage |
|-----------|-------------------|--------------------|--------------------|----------------------|
| Postgres Memory | $35/month | $15/month | $12/month | **$3/month** |
| Postgres Volume | $3/month | $1.50/month | $0.50/month | **$1/month** |
| Backup Size | $2/month | $1/month | $0.30/month | **$0.70/month** |
| **Total Savings** | - | **$20-30/month** | **$25-35/month** | **$5/month extra** |

**TimescaleDB provides an additional $5/month savings** vs app-level retention.

### Scenario B: Without TimescaleDB (App-Level Only)

| Component | Without Retention | With App Retention | Savings |
|-----------|-------------------|--------------------|---------|
| Postgres Memory | $35/month | $15/month | **$20/month** |
| Postgres Volume | $3/month | $1.50/month | **$1.50/month** |
| Backup Size | $2/month | $1/month | **$1/month** |
| **Total Savings** | - | **$20-30/month** | - |

**App-level retention still provides significant savings** without TimescaleDB.

---

## Section 5: Decision Checklist

Use this checklist to decide whether to pursue TimescaleDB:

### Check Availability
- [ ] Contacted Railway support about TimescaleDB
- [ ] Confirmed TimescaleDB is/isn't available
- [ ] If available: Got enablement instructions

### Evaluate Benefits
- [ ] Estimated additional savings ($5/month)
- [ ] Considered compression benefits (90% space savings)
- [ ] Assessed migration complexity

### Make Decision

**Choose Option A (Enable TimescaleDB) if:**
- [x] TimescaleDB available on Railway
- [x] Additional $5/month savings worthwhile
- [x] Willing to run migrations 004 + 014
- [x] Can monitor compression effectiveness

**Choose Option B (Keep App-Level) if:**
- [x] TimescaleDB not available
- [x] Don't want migration complexity
- [x] Phase 2 savings ($20-30/month) sufficient
- [x] Prefer application-level control

---

## Section 6: Rollback Procedures

### If TimescaleDB Causes Issues

**Scenario:** You enabled TimescaleDB but need to rollback.

**Steps:**
1. **Disable compression** (immediate):
   ```sql
   SELECT remove_compression_policy('orderbook_snapshots');
   SELECT remove_compression_policy('ohlcv_bars');
   SELECT remove_compression_policy('trades');
   ```

2. **Re-enable app-level retention:**
   ```python
   # In trading_loop.py, uncomment:
   self.scheduler.add_periodic_task(
       task_id="retention_cleanup_all",
       func=self.retention_tasks.cleanup_all_task,
       interval_seconds=86400,
   )
   ```

3. **Keep hypertables** (they're backward-compatible):
   - No need to drop hypertables
   - They work like regular tables
   - Just without compression/retention benefits

**Data safety:** No data loss during rollback. Compression and retention are non-destructive when disabled.

---

## Section 7: Documentation Updates

### If You Enable TimescaleDB

**Update these files:**

1. **ARCHITECTURE.md**:
   ```markdown
   ## Database: PostgreSQL with TimescaleDB

   We use TimescaleDB for:
   - Automatic compression of time-series data (>7 days old)
   - Automatic retention policies
   - Optimized time-series queries

   See: migrations/004 (hypertables) and 014 (retention)
   ```

2. **F6_RETENTION_POLICY_REPORT.md**:
   ```markdown
   ## Update (2026-02-XX)

   TimescaleDB enabled on Railway. Retention policies are now:
   - Automatic via TimescaleDB (migrations 004 + 014)
   - Application-level retention disabled

   See: docs/deployment/TIMESCALEDB_EVALUATION.md
   ```

3. **railway.toml** comments:
   ```toml
   # Postgres with TimescaleDB enabled
   # Compression policies reduce volume costs by ~90%
   # See: docs/deployment/TIMESCALEDB_EVALUATION.md
   ```

### If You Stay with App-Level

**Update these files:**

1. **F6_RETENTION_POLICY_REPORT.md**:
   ```markdown
   ## Update (2026-02-XX)

   Confirmed: Railway does not support TimescaleDB.

   Using application-level retention (Phase 2):
   - RetentionManager in src/polytrader/data/storage/retention_manager.py
   - Scheduled daily cleanup at 3 AM UTC
   - Configurable via environment variables

   See: docs/deployment/DATA_RETENTION_DEPLOYMENT.md
   ```

2. **ARCHITECTURE.md**:
   ```markdown
   ## Database: PostgreSQL (standard)

   Railway Postgres does not support TimescaleDB.
   Data retention handled at application level.

   See: docs/deployment/DATA_RETENTION_DEPLOYMENT.md
   ```

---

## Conclusion

**Phase 4 is optional** - you've already achieved significant savings from Phases 1-3.

**Recommended approach:**
1. Check TimescaleDB availability (15 minutes)
2. If available and worthwhile: Enable (2-3 hours)
3. If not available: Document decision and move on

**Total time investment:** 15 minutes to 3 hours
**Potential additional savings:** $0-5/month

**Related Docs:**
- [DATA_RETENTION_DEPLOYMENT.md](./DATA_RETENTION_DEPLOYMENT.md) - Phase 2 (app-level retention)
- [F6_RETENTION_POLICY_REPORT.md](../audit/F6_RETENTION_POLICY_REPORT.md) - Original analysis
- [migrations/004_timescaledb_hypertables.sql](../../migrations/004_timescaledb_hypertables.sql)
- [migrations/014_add_retention_policies.sql](../../migrations/014_add_retention_policies.sql)
