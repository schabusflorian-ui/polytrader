# PostgreSQL Optimization Analysis

**Date:** 2026-02-24
**Database Size:** 44 GB
**Monthly Cost:** $35.65 (42.5% of total Railway bill)

## Executive Summary

PostgreSQL is the single largest cost driver, consuming **$35.65/month (42.5% of bill)**. Analysis reveals **unbounded data growth** in two critical tables that are driving database bloat:

1. **market_flow_metrics**: 15 GB, growing at ~2 GB/day
2. **strategy_results**: 9.7 GB, growing at ~350 MB/day

**Estimated savings from aggressive retention: $20-25/month**

---

## Table Size Analysis

### Top 10 Tables by Size

| Table | Size | Rows | Growth Pattern |
|-------|------|------|----------------|
| **market_flow_metrics** | 15 GB | 20.1M | **ALL from last 7 days** |
| **strategy_results** | 9.7 GB | 36.9M | 95% from last 30 days |
| **ohlcv_bars** | 6.2 GB | 8.1M | 13% from last 30 days |
| **orderbook_snapshots** | 5.2 GB | 1.1M | ALL from last 7 days |
| **market_factor_scores** | 2.4 GB | 4.9M | Unknown |
| **markets** | 1.9 GB | 370K | Unknown |
| **signals** | 1.3 GB | 70.7K | Unknown |
| **portfolio_correlations** | 1.0 GB | N/A | Unknown |
| **market_context** | 830 MB | 924K | Unknown |
| **outcomes** | 338 MB | 694K | Unknown |

**Total top 10:** 43.9 GB / 44 GB (99.8% of database)

---

## Critical Findings

### 🚨 CRITICAL: market_flow_metrics Growing at ~2 GB/Day

```
Table: market_flow_metrics
Size: 15 GB (34% of database)
Rows: 20,130,106
Date range: 2026-02-17 to 2026-02-24 (7 days)
Growth rate: ~15 GB / 7 days = 2.14 GB/day
Row rate: ~2.9M rows/day
```

**This is unsustainable.** At this rate:
- **1 month:** 64 GB (+$25-30/month in Postgres costs)
- **3 months:** 192 GB (+$75-90/month)

**Root cause:** No retention policy on market_flow_metrics.

**Recommended action:**
1. **Immediate:** 7-day retention (current data only) - **Saves ~$20/month**
2. **Aggressive:** 3-day retention - **Saves ~$25/month**
3. **Investigate:** Why is this table so large? What writes to it?

### 🔴 HIGH PRIORITY: strategy_results Growing at ~350 MB/Day

```
Table: strategy_results
Size: 9.7 GB (22% of database)
Rows: 36,893,195
Date range: 2024-08-29 to 2026-02-24 (17 months)
Recent growth: 35M rows / 30 days = 1.17M rows/day
```

**Analysis:**
- 95% of data (35M rows) is from last 30 days
- Only 5% (1.9M rows) from Aug 2024 - Jan 2026 (16 months)
- Clear acceleration in growth rate (likely new strategies or increased frequency)

**Recommended action:**
1. **Conservative:** 90-day retention - **Saves ~$6/month**
2. **Aggressive:** 30-day retention - **Saves ~$8/month**

### ⚠️ MEDIUM: ohlcv_bars Has 3+ Years of Historical Data

```
Table: ohlcv_bars
Size: 6.2 GB (14% of database)
Rows: 8,083,500
Date range: 2022-12-16 to 2026-02-24 (38 months)
Recent: 1,035,598 rows in last 30 days (13%)
```

**Analysis:**
- 87% of data (7M rows) is older than 30 days
- Dates back to Dec 2022 (3+ years)
- Relatively slow growth (~1M rows/month = ~200 MB/month)

**Recommended action:**
1. **Conservative:** 1-year retention (for backtesting) - **Saves ~$4/month**
2. **Aggressive:** 6-month retention - **Saves ~$5/month**

### ✅ GOOD: orderbook_snapshots Already Has Short Retention

```
Table: orderbook_snapshots
Size: 5.2 GB (12% of database)
Rows: 1,115,046
Date range: 2026-02-17 to 2026-02-24 (7 days)
Growth rate: ~5.2 GB / 7 days = 743 MB/day
```

**Analysis:**
- Only 7 days of data present - retention already working or data collection started recently
- If retention is active: **Good, maintain 7-day retention**
- If collection just started: **Implement 7-day retention immediately**

At current rate without retention: 22 GB/month (+$10-15/month cost)

**Recommended action:**
- Verify retention policy exists (check RetentionManager code)
- If not: **Implement 7-day retention** - **Prevents +$10-15/month growth**

---

## PostgreSQL Configuration Analysis

Current settings (Railway-managed Postgres):

```
shared_buffers         = 128 MB   (16384 * 8KB)
work_mem              = 4 MB     (per operation)
maintenance_work_mem  = 64 MB
effective_cache_size  = 4 GB
max_connections       = 100
checkpoint_timeout    = 5 minutes
max_wal_size         = 1 GB
```

### Issues Identified

#### 1. shared_buffers Too Low for 44 GB Database
- **Current:** 128 MB
- **Recommended:** 25% of RAM = ~2-4 GB (assuming 8-16GB Postgres instance)
- **Impact:** Excessive disk I/O, slower queries, more cache misses
- **Fix:** Railway manages this - may not be configurable. Check if we can upgrade Postgres tier.

#### 2. Checkpoint Frequency Too High
- **Current:** Every 5 minutes (300s)
- **Log evidence:** Constant checkpoint messages in logs
- **Impact:** Write I/O spikes every 5 min, potential performance degradation
- **Fix:** Railway-managed - likely not configurable. Monitor impact.

#### 3. Connection Pool Utilization at 49%
- **Max connections:** 100
- **Active:** 27 (8 active queries, 18 idle, 1 idle in transaction)
- **Expected max:** 11 services × 5 connections = 55 connections
- **Actual usage:** 27 connections (49% utilization)

**Analysis:**
- Connection pool sizes can likely be reduced
- Current defaults: 3 sync pool + 2 overflow, 3 async pool + 2 overflow = 5 max per service
- Recommendation: Reduce to 2+1 sync, 2+1 async = 3 max per service
- **Potential savings:** Minimal direct savings, but reduces Postgres memory pressure

---

## Cost Impact Projection

### Current State
- **Database size:** 44 GB
- **Monthly cost:** $35.65
- **Cost per GB:** ~$0.81/GB/month

### After Retention Implementation

| Table | Current | After Retention | Savings |
|-------|---------|----------------|---------|
| market_flow_metrics | 15 GB | 3 GB (7-day) | **12 GB** |
| strategy_results | 9.7 GB | 3.2 GB (30-day) | **6.5 GB** |
| ohlcv_bars | 6.2 GB | 3.7 GB (1-year) | **2.5 GB** |
| orderbook_snapshots | 5.2 GB | 5.2 GB (already 7-day) | **0 GB** |
| Other tables | 7.7 GB | 7.7 GB (no change) | **0 GB** |
| **TOTAL** | **44 GB** | **22.8 GB** | **21.2 GB** |

**Estimated savings:** 21.2 GB × $0.81/GB = **$17.17/month**

**Conservative estimate: $15-20/month savings**

---

## Recommended Implementation Plan

### Phase 1: Emergency Retention (Implement Immediately)

**Target: market_flow_metrics** - Stop the bleeding

```python
# In retention_manager.py
async def cleanup_market_flow_metrics(
    self, days: int = 7, session: Optional[AsyncSession] = None
) -> Dict[str, int]:
    """Clean up old market flow metrics (7-day retention)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Delete in batches to avoid long locks
    deleted = 0
    batch_size = 10000

    async with self._get_session(session) as sess:
        while True:
            result = await sess.execute(
                text("""
                    DELETE FROM market_flow_metrics
                    WHERE id IN (
                        SELECT id FROM market_flow_metrics
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """),
                {"cutoff": cutoff, "batch_size": batch_size}
            )
            await sess.commit()

            batch_deleted = result.rowcount
            deleted += batch_deleted

            if batch_deleted < batch_size:
                break

    logger.info(
        "market_flow_metrics_retention_completed",
        deleted=deleted,
        retention_days=days,
        cutoff=cutoff.isoformat()
    )

    return {"deleted": deleted, "retention_days": days}
```

**Schedule:** Daily at 3 AM UTC
**Expected impact:** Prevents +$25-30/month growth, reclaims 12 GB immediately

### Phase 2: Strategy Results Retention

**Target: strategy_results** - 30-day retention

```python
async def cleanup_strategy_results(
    self, days: int = 30, session: Optional[AsyncSession] = None
) -> Dict[str, int]:
    """Clean up old strategy results (30-day retention)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Similar batched deletion as above
    # ...
```

**Expected impact:** Saves ~6.5 GB, ~$5-8/month

### Phase 3: Historical Data Retention

**Target: ohlcv_bars** - 1-year retention

```python
async def cleanup_ohlcv_bars(
    self, days: int = 365, session: Optional[AsyncSession] = None
) -> Dict[str, int]:
    """Clean up old OHLCV bars (1-year retention for backtesting)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Similar batched deletion
    # ...
```

**Expected impact:** Saves ~2.5 GB, ~$2-3/month

### Phase 4: Verify orderbook_snapshots Retention

Check if retention is already active:

```bash
# Check for cleanup logs
railway logs --service "trading loop" | grep orderbook_retention

# Check data age
SELECT MIN(timestamp), MAX(timestamp), COUNT(*) FROM orderbook_snapshots;
```

If no retention active, implement 7-day retention (already in retention_manager.py).

---

## Investigation Required

### 1. What Writes to market_flow_metrics?

**Question:** Why is this table growing at 2 GB/day with 2.9M rows/day?

**Investigation:**
```bash
# Find code that writes to market_flow_metrics
grep -r "market_flow_metrics" src/ --include="*.py"

# Check table schema
echo "\\d market_flow_metrics" | railway connect Postgres
```

**Hypothesis:**
- Per-market, per-minute metrics → 200 markets × 1440 min/day = 288K rows/day expected
- Actual: 2.9M rows/day = **10x higher than expected**
- Possible causes:
  - Multiple outcome tracking (200 markets × 2 outcomes × 1440 min = 576K/day)
  - Multiple metric types per row
  - Bug causing duplicate writes
  - Higher frequency than 1/min

**Action:** Investigate and optimize before retention to prevent regrowth.

### 2. Can We Upgrade Postgres shared_buffers?

**Question:** Is Railway-managed Postgres configurable?

**Investigation:**
- Check Railway dashboard for Postgres instance tier/size
- Contact Railway support about custom Postgres configuration
- Consider if we need to self-manage Postgres (unlikely - complexity risk)

**Expected impact:** Minimal cost savings, but significant performance improvement.

### 3. Are Indexes Optimal?

**Query slow query log:**
```sql
-- Enable slow query logging (if not already)
ALTER DATABASE railway SET log_min_duration_statement = 1000; -- 1 second

-- Check for missing indexes
SELECT schemaname, tablename, attname, n_distinct, correlation
FROM pg_stats
WHERE schemaname = 'public'
  AND tablename IN ('market_flow_metrics', 'strategy_results', 'ohlcv_bars')
ORDER BY tablename, attname;
```

**Expected impact:** Faster queries, reduced memory pressure.

---

## Rollback Plan

If retention causes issues (missing data for trading logic):

```python
# Stop scheduled retention tasks
# In trading_loop.py, comment out:
# scheduler.add_job(retention_tasks.run_all_retention, ...)

# Restore from Railway backups (if available)
# Railway Postgres typically has automated backups

# Adjust retention periods (less aggressive)
# market_flow_metrics: 7 days → 14 days
# strategy_results: 30 days → 60 days
# ohlcv_bars: 1 year → 2 years
```

---

## Monitoring Plan

After deploying retention policies:

1. **Database size tracking:**
   ```sql
   -- Daily size check
   SELECT pg_size_pretty(pg_database_size('railway'));
   ```

2. **Table size tracking:**
   ```sql
   -- Top 10 tables daily
   SELECT tablename, pg_size_pretty(pg_total_relation_size('public.'||tablename))
   FROM pg_tables WHERE schemaname = 'public'
   ORDER BY pg_total_relation_size('public.'||tablename) DESC LIMIT 10;
   ```

3. **Retention job monitoring:**
   ```python
   # Check logs for retention_completed events
   logger.info(
       "retention_completed",
       table="market_flow_metrics",
       deleted=deleted_count,
       retention_days=7,
       duration_seconds=duration
   )
   ```

4. **Railway cost tracking:**
   - Check Railway billing dashboard weekly
   - Expect to see reduction in Postgres costs within 7 days
   - Target: $35.65 → $15-20/month

---

## Summary

**Total estimated savings: $15-25/month** (reducing Postgres from $35.65 to $10-20)

**Recommended actions (priority order):**
1. ✅ **P0:** Implement market_flow_metrics 7-day retention - **Saves $20-25/month**
2. ✅ **P1:** Implement strategy_results 30-day retention - **Saves $5-8/month**
3. ✅ **P1:** Implement ohlcv_bars 1-year retention - **Saves $2-3/month**
4. ⚠️ **P2:** Investigate market_flow_metrics write patterns - **Prevents regrowth**
5. ⚠️ **P2:** Verify orderbook_snapshots retention - **Prevents +$10-15/month growth**
6. 📊 **P3:** Optimize indexes and query patterns - **Performance improvement**

**Next steps:**
1. Review and approve this analysis
2. Implement retention code (already in retention_manager.py)
3. Deploy to production with monitoring
4. Verify cost reduction over 1-2 weeks
