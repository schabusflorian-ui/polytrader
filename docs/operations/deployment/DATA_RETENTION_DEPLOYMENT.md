# Data Retention System - Deployment Guide

**Context:** Phase 2 of the memory optimization plan. Expected savings: $20-30/month by preventing unbounded Postgres growth.

**Problem:** orderbook_snapshots reaches 1M rows in 2-4 days (576k rows/day). Without retention, Postgres memory and storage costs explode.

**Solution:** Application-level retention policies that automatically delete old data.

---

## Overview

This system implements automatic data cleanup for high-growth tables:
- **orderbook_snapshots**: 30 days (default, configurable)
- **ohlcv_bars**: 1 year (default, configurable)
- **trades**: 2 years (default, configurable)
- **market_context**: 90 days (existing cleanup, now configurable)

### Why Application-Level Retention?

Railway Postgres doesn't have TimescaleDB by default, so migration 014's automatic retention policies don't work.
This application-level approach provides the same benefits without requiring TimescaleDB.

**Reference:**
- [F6_RETENTION_POLICY_REPORT.md](../audit/F6_RETENTION_POLICY_REPORT.md) - Full analysis
- [migrations/014_add_retention_policies.sql](../../migrations/014_add_retention_policies.sql) - TimescaleDB version

---

## Deployment

### Step 1: Code Deployment

The retention system is already integrated into the codebase:
- ✅ `src/polytrader/data/storage/retention_manager.py` - Cleanup logic
- ✅ `src/polytrader/orchestration/scheduled_tasks/retention_tasks.py` - Scheduled jobs
- ✅ `src/polytrader/orchestration/trading_loop.py` - Integration

When you deploy to Railway, the retention tasks will automatically be scheduled.

### Step 2: Configuration (Optional)

Default retention periods are aggressive (optimized for cost):
- orderbook_snapshots: 30 days
- ohlcv_bars: 365 days (1 year)
- trades: 730 days (2 years)
- market_context: 90 days

**To override**, add environment variables in Railway dashboard:

```bash
# Conservative settings (more data retained)
ORDERBOOK_RETENTION_DAYS=90
OHLCV_RETENTION_DAYS=730
TRADES_RETENTION_DAYS=1825

# Aggressive settings (maximum cost savings)
ORDERBOOK_RETENTION_DAYS=30
OHLCV_RETENTION_DAYS=365
TRADES_RETENTION_DAYS=730
```

### Step 3: First Deployment

⚠️ **IMPORTANT**: First cleanup may take 30-60 minutes!

The first time retention runs, it will delete ALL data older than the retention period.
This is a large DELETE operation that can take significant time.

**Timeline:**
- **Days 4-5**: Deploy code to Railway
- **Day 6 (3 AM UTC)**: First automatic cleanup runs
  - Monitor logs for `retention_cleanup_all_task_starting`
  - Watch Postgres CPU/memory in Railway metrics
  - Expect 30-60 minute duration
  - Look for `retention_cleanup_all_task_completed` with deletion counts

- **Day 7 onwards**: Daily cleanup runs
  - Should complete in <5 minutes (only delta cleanup)
  - Postgres memory should stabilize

### Step 4: Verification

**Check logs** (Railway logs viewer for paper-trading service):
```
# Look for these events (run at 3 AM UTC daily):
retention_cleanup_all_task_starting
orderbook_retention_task_completed deleted=15000000 retention_days=30
ohlcv_retention_task_completed deleted=500000 retention_days=365
trades_retention_task_completed deleted=10000 retention_days=730
retention_cleanup_all_task_completed total_deleted=15510000
```

**Check database** (via Railway dashboard or psql):
```sql
-- Verify row counts are stable
SELECT
  'orderbook_snapshots' as table,
  COUNT(*) as total_rows,
  COUNT(*) FILTER (WHERE timestamp > NOW() - INTERVAL '30 days') as recent_rows,
  COUNT(*) FILTER (WHERE timestamp < NOW() - INTERVAL '30 days') as old_rows
FROM orderbook_snapshots;

-- Expected results after retention is working:
-- total_rows: ~17M (30 days × 576k rows/day)
-- recent_rows: ~17M
-- old_rows: ~0
```

**Check Railway metrics**:
- Postgres memory usage should stabilize or decrease
- Volume (disk) usage should stabilize
- Backup size should decrease

---

## Monitoring

### Hourly Stats Logging

Every hour, the system logs retention statistics:
```
retention_stats table=orderbook_snapshots total_rows=17234567 old_rows=0 retention_days=30
retention_stats table=ohlcv_bars total_rows=5123456 old_rows=123 retention_days=365
retention_stats table=trades total_rows=89012 old_rows=0 retention_days=730
```

**What to watch for:**
- **old_rows > 0 for extended period**: Cleanup might be failing
- **total_rows growing unbounded**: Cleanup not running
- **total_rows stable**: ✅ Retention is working

### Alert Thresholds

Set up alerts for these scenarios:
1. **old_rows > 1M for orderbook_snapshots**: Cleanup might be stuck
2. **total_rows > 50M for orderbook_snapshots**: Approaching dangerous levels
3. **retention_cleanup_all_task_failed**: Immediate investigation required

---

## Troubleshooting

### Cleanup Takes Too Long

**Symptom:** First cleanup exceeds 60 minutes, times out

**Cause:** Too much old data to delete in one pass

**Fix:**
```bash
# Option A: Increase retention period temporarily
ORDERBOOK_RETENTION_DAYS=60  # Reduce amount to delete

# Option B: Manual cleanup first (via psql):
DELETE FROM orderbook_snapshots WHERE timestamp < NOW() - INTERVAL '90 days';
VACUUM ANALYZE orderbook_snapshots;

# Then deploy with ORDERBOOK_RETENTION_DAYS=30
```

### Cleanup Fails with Lock Timeout

**Symptom:** `retention_cleanup_all_task_failed error=lock_timeout`

**Cause:** Large DELETE holds table lock, conflicts with active queries

**Fix:**
- Cleanup runs at 3 AM UTC to avoid peak hours
- If still conflicting, consider running cleanup in smaller batches
- Increase `lock_timeout` in `data/storage/database.py` (currently 10s)

### Retention Stats Show old_rows Growing

**Symptom:** Hourly stats show `old_rows` increasing daily

**Cause:** Cleanup task not running or failing silently

**Fix:**
```bash
# Check if task is scheduled
# In Railway logs, search for: "retention_tasks_scheduled"

# If missing, verify trading loop startup
# Look for: "trading_loop_started"

# If task is running but failing, check error logs
# Search for: "retention_cleanup_all_task_failed"
```

### Factor Calculations Fail After Cleanup

**Symptom:** `factor_calculation_failed` or `low_factor_coverage` after cleanup starts

**Cause:** Factors need recent orderbook data (30 days is sufficient for most factors)

**Fix:**
- Verify `orderbook_retention_days >= 30`
- If specific factors need longer history, increase retention
- Document factor-specific requirements

---

## Manual Operations

### Run Cleanup Manually

If you need to trigger cleanup outside the daily schedule:

```python
# Via Python console or script
from polytrader.data.storage import get_database
from polytrader.data.storage.retention_manager import RetentionManager

database = get_database()
retention_manager = RetentionManager(database)

# Clean all tables
result = await retention_manager.cleanup_all()
print(f"Deleted {result}")

# Or clean specific table
result = await retention_manager.cleanup_orderbook_snapshots(days=30)
print(f"Deleted {result['deleted']} orderbook rows")
```

### Get Retention Statistics

```python
from polytrader.data.storage import get_database
from polytrader.data.storage.retention_manager import RetentionManager

database = get_database()
retention_manager = RetentionManager(database)

stats = await retention_manager.get_retention_stats()
for table, data in stats.items():
    print(f"{table}: {data['total_rows']:,} rows, {data['old_rows']:,} old")
```

### Change Retention Period Mid-Flight

```bash
# In Railway dashboard, update environment variable
ORDERBOOK_RETENTION_DAYS=60  # Was 30, now 60

# Redeploy the paper-trading service
# Next cleanup (3 AM UTC) will use new retention period

# NOTE: This does NOT restore deleted data
# It only affects future cleanups
```

---

## Cost Impact Analysis

### Expected Savings (after 30 days)

**Before retention:**
- orderbook_snapshots: Growing unbounded (>1M rows in 2-4 days)
- Postgres memory: ~$35/month and rising
- Volume storage: ~$3/month and rising
- Backup size: Growing proportionally

**After retention:**
- orderbook_snapshots: Stable at ~17M rows (30 days × 576k/day)
- Postgres memory: ~$15-20/month (stable)
- Volume storage: ~$1/month (stable)
- Backup size: Reduced by 50-70%

**Net savings: $20-30/month**

### Verification Timeline

- **Week 1**: Deploy and first cleanup
  - Postgres memory may not drop immediately
  - Large DELETE creates temporary overhead

- **Week 2**: Cleanup running daily
  - Postgres memory should start stabilizing
  - Row counts become consistent

- **Week 3**: Postgres memory optimizes
  - VACUUM reclaims space
  - Indexes rebuild more efficiently
  - Memory usage drops to steady state

- **Week 4**: Measure final impact
  - Compare Railway billing before/after
  - Verify row counts are stable
  - Confirm no performance degradation

---

## Testing

Comprehensive unit tests verify the retention manager:

```bash
# Run retention manager tests
pytest tests/unit/data/test_retention_manager.py -v

# Expected output:
# test_cleanup_orderbook_snapshots_success PASSED
# test_cleanup_ohlcv_bars_success PASSED
# test_cleanup_trades_success PASSED
# test_cleanup_all_success PASSED
# test_retention_stats PASSED
# ... (15 tests total)
```

### Integration Testing

Before deploying to production, test on staging:

1. **Populate test data** (simulate 60 days of data)
2. **Set aggressive retention** (ORDERBOOK_RETENTION_DAYS=7)
3. **Run cleanup manually**
4. **Verify row counts**
5. **Check factor calculations still work**

---

## Rollback

If retention causes issues:

### Option 1: Disable Cleanup Tasks

```python
# In trading_loop.py, comment out retention task scheduling
# self.scheduler.add_periodic_task(
#     task_id="retention_cleanup_all",
#     func=self.retention_tasks.cleanup_all_task,
#     interval_seconds=86400,
# )
```

### Option 2: Increase Retention Periods

```bash
# In Railway dashboard
ORDERBOOK_RETENTION_DAYS=365  # Very conservative
OHLCV_RETENTION_DAYS=1825     # 5 years
TRADES_RETENTION_DAYS=2555    # 7 years
```

### Option 3: Restore from Backup

Railway provides daily backups. If data was deleted incorrectly:

1. Go to Railway → Postgres service → Backups
2. Select backup from before cleanup
3. Restore to new instance
4. Point services to new instance

**WARNING:** This loses all data created after the backup.

---

## FAQ

### Q: Why 30 days for orderbook?

**A:** Factors typically need 7-30 days of data. 30 days balances cost savings ($20-30/month) with data availability.
If your factors need longer history, increase ORDERBOOK_RETENTION_DAYS.

### Q: Can I use different retention for different markets?

**A:** Not currently. Retention applies uniformly to all rows older than the cutoff.
If you need market-specific retention, file a feature request.

### Q: What happens if cleanup fails mid-DELETE?

**A:** The DELETE is transactional (within `async with session.commit()`). If it fails, nothing is deleted.
Cleanup will retry on next run (24 hours later).

### Q: Does this work with TimescaleDB?

**A:** Yes! If Railway enables TimescaleDB, you can use BOTH:
- Application-level retention (this system)
- TimescaleDB automatic retention (migration 014)

Application-level runs daily at 3 AM. TimescaleDB runs continuously.
They won't conflict - TimescaleDB will find no old data to delete.

### Q: Can I archive data before deletion?

**A:** Not currently. Deletion is permanent. If you need archival:
1. Export data to S3/GCS before deletion
2. Modify `retention_manager.py` to export before DELETE
3. File a feature request for built-in archival

---

## Next Steps

After Phase 2 (Data Retention) is complete:
- **Phase 3**: Right-size service allocations (Days 11-14)
- **Phase 4**: Check TimescaleDB availability (Days 15-21)

**Reference:** [Full optimization plan](/Users/florianschabus/.claude/plans/indexed-hopping-lemur.md)
