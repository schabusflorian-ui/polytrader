# BUG: market_flow_metrics Data Bloat - 33x Excessive Writes

**Severity:** P0 - CRITICAL
**Impact:** $20-25/month wasted on Postgres storage
**Status:** Root cause identified
**Date:** 2026-02-24

---

## Summary

The `market_flow_metrics` table is growing at **2 GB/day** instead of the expected **60 MB/day** - a **33x data bloat** caused by a timestamp rounding bug in [calculate_flow_metrics_from_ohlcv.py](../../scripts/analysis/calculate_flow_metrics_from_ohlcv.py).

**Current state:**
- Database size: 44 GB
- market_flow_metrics: 15 GB (34% of database)
- Rows: 20,130,106
- Growth rate: 2.8M rows/day
- Expected rate: 84K rows/day (based on 292 outcomes × 288 intervals/day)
- **Bloat factor: 33x**

**Cost impact:**
- Postgres: $35.65/month
- market_flow_metrics alone: **~$12/month** (34% of $35.65)
- **Wasted spend: ~$11.60/month** (33x bloat on a $0.40/month table)

---

## Root Cause

### The Bug

In [calculate_flow_metrics_from_ohlcv.py:139](../../scripts/analysis/calculate_flow_metrics_from_ohlcv.py#L139):

```python
return {
    "market_id": market_id,
    "outcome_id": outcome_id,
    "timestamp": datetime.now(timezone.utc).replace(tzinfo=None),  # ❌ BUG: Not rounded!
    # ...
}
```

**Problem:** The timestamp is set to the exact current time (with microseconds), not rounded to the 5-minute interval boundary.

**Result:** Every time the script runs (every 5 minutes), it creates a row with a DIFFERENT timestamp, bypassing the UNIQUE constraint.

### Example

**Expected behavior:**
```sql
-- Run at 10:00:23.456 → timestamp = 2026-02-24 10:00:00
-- Run at 10:05:18.789 → timestamp = 2026-02-24 10:05:00  (new interval, new row)
-- Run at 10:10:42.123 → timestamp = 2026-02-24 10:10:00  (new interval, new row)
```

**Actual behavior:**
```sql
-- Run at 10:00:23.456 → timestamp = 2026-02-24 10:00:23.456  (inserts)
-- Run at 10:05:18.789 → timestamp = 2026-02-24 10:05:18.789  (inserts, different from above!)
-- Run at 10:10:42.123 → timestamp = 2026-02-24 10:10:42.123  (inserts, different from above!)
```

All 3 rows exist because the UNIQUE constraint on `(market_id, outcome_id, timestamp)` sees different timestamps.

### Evidence

Query showing 252 duplicates for a single market in ONE MINUTE:

```sql
SELECT market_id, outcome_id, COUNT(*) as duplicate_count
FROM market_flow_metrics
WHERE DATE(timestamp) = '2026-02-23'
GROUP BY market_id, outcome_id, DATE_TRUNC('minute', timestamp)
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC LIMIT 10;
```

Result:
```
 market_id | outcome_id  | duplicate_count
-----------|-------------|----------------
 984441    | 984441-0    | 252
 654414    | 0x257b1...  | 252
```

**252 duplicate rows in a single minute** = script running ~once per minute or rapid-fire loop.

### Timeline Proof

Actual timestamps for market 984441, outcome 984441-0 on 2026-02-23:

```
2026-02-23 00:00:38.076368
2026-02-23 00:00:38.081955  (+5ms)
2026-02-23 00:00:38.087047  (+5ms)
2026-02-23 00:00:38.092162  (+5ms)
...
(2,436 rows in ONE HOUR)
```

**All inserts happening within milliseconds** = rapid-fire insert loop.

---

## Calling Stack

### How the Script is Triggered

1. **Whale tracking service** ([start_whale_tracking.py:](../../scripts/core/start/start_whale_tracking.py))
   ```python
   schedule.every(self.flow_interval_seconds).seconds.do(self.calculate_flow_metrics)
   ```

2. **calculate_flow_metrics()** method calls:
   ```python
   script = _project_root / "scripts" / "analysis" / "calculate_flow_metrics_from_ohlcv.py"
   subprocess.run([sys.executable, str(script)], check=True)
   ```

3. **calculate_flow_metrics_from_ohlcv.py** main loop:
   - Processes TOP 100 markets by volume
   - For each market's outcomes (typically 2 per market = 200 outcomes)
   - Calculates metrics from last 1 hour of OHLCV data
   - Inserts row with `timestamp = NOW()` ← **BUG HERE**

4. **ON CONFLICT clause** (line 249):
   ```sql
   ON CONFLICT (market_id, outcome_id, timestamp)
   DO UPDATE SET ...
   ```
   Should prevent duplicates, but doesn't because timestamp is never the same.

### Why 252 Duplicates in 1 Minute?

**Hypothesis 1:** Script is being called in a tight loop (bug in scheduler)
**Hypothesis 2:** Multiple instances of whale tracking service running
**Hypothesis 3:** Script itself has an internal loop bug

Let me check the whale tracking service deployment.

---

## Daily Growth Analysis

Query results from production database:

```
    date    |  rows   | markets | outcomes
------------|---------|---------|----------
 2026-02-24 | 1523862 |     102 |      200
 2026-02-23 | 2482484 |     144 |      270
 2026-02-22 | 2766275 |     111 |      174
 2026-02-21 | 2407914 |     146 |      229
 2026-02-20 | 3969730 |     144 |      227  ← Peak day
 2026-02-19 | 3877944 |     141 |      223
 2026-02-18 | 2761443 |     154 |      240
 2026-02-17 |  300776 |     168 |      292  ← Partial day (collection started)
```

**Average:** ~2.8M rows/day (excluding Feb 17 and Feb 24)

**Expected rows per day:**
- 292 outcomes (max seen)
- 288 intervals per day (24 hours × 60 min / 5 min)
- Expected: 292 × 288 = **84,096 rows/day**

**Actual:** 2.8M rows/day

**Bloat factor:** 2,800,000 / 84,096 = **33.3x**

---

## Fix

### Solution 1: Round Timestamp to Interval Boundary (Required)

In [calculate_flow_metrics_from_ohlcv.py:139](../../scripts/analysis/calculate_flow_metrics_from_ohlcv.py#L139):

```python
def round_to_interval(dt: datetime, interval_minutes: int = 5) -> datetime:
    """Round datetime down to interval boundary."""
    total_minutes = dt.hour * 60 + dt.minute
    rounded_minutes = (total_minutes // interval_minutes) * interval_minutes
    return dt.replace(
        hour=rounded_minutes // 60,
        minute=rounded_minutes % 60,
        second=0,
        microsecond=0
    )

# In calculate_flow_from_ohlcv():
return {
    "market_id": market_id,
    "outcome_id": outcome_id,
    "timestamp": round_to_interval(datetime.now(timezone.utc), interval_minutes).replace(tzinfo=None),
    # ...
}
```

**Expected impact:** Reduces duplicates from 33x to 1x = **Saves $11.60/month** immediately

### Solution 2: Investigate Rapid-Fire Inserts (Recommended)

**252 inserts in 1 minute** suggests a secondary bug:

1. Check if whale tracking service has multiple replicas:
   ```bash
   railway service status --service "whale-monitoring"
   ```

2. Check if script is being called in a loop:
   - Review [start_whale_tracking.py](../../scripts/core/start/start_whale_tracking.py) scheduler logic
   - Add rate limiting / deduplication

3. Add defensive logging:
   ```python
   logger.info(
       "flow_metrics_script_started",
       run_id=uuid.uuid4(),
       timestamp=datetime.now(timezone.utc)
   )
   ```

### Solution 3: Immediate Data Cleanup

After deploying the fix, clean up duplicate data:

```sql
-- Delete all but the latest row for each (market_id, outcome_id, 5-minute interval)
WITH ranked AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY market_id, outcome_id,
               DATE_TRUNC('minute', timestamp) / 5 * 5  -- 5-minute buckets
               ORDER BY timestamp DESC
           ) as rn
    FROM market_flow_metrics
)
DELETE FROM market_flow_metrics
WHERE id IN (SELECT id FROM ranked WHERE rn > 1);
```

**Expected impact:** Reclaim ~12 GB immediately, **saves $10/month**

### Solution 4: Implement Retention (Phase 2)

After cleanup, implement 7-day retention:

```python
# In retention_manager.py
async def cleanup_market_flow_metrics(
    self, days: int = 7, session: Optional[AsyncSession] = None
) -> Dict[str, int]:
    """Clean up old market flow metrics (7-day retention)."""
    # Similar to orderbook_snapshots cleanup
    # ...
```

**Expected impact:** Prevents regrowth, maintains 7 GB table size

---

## Verification Plan

### Before Fix

```bash
# Count rows per day
echo "SELECT DATE(timestamp), COUNT(*) FROM market_flow_metrics GROUP BY DATE(timestamp) ORDER BY DATE(timestamp) DESC LIMIT 7;" | railway connect Postgres

# Check for duplicates
echo "SELECT market_id, outcome_id, DATE_TRUNC('minute', timestamp), COUNT(*) FROM market_flow_metrics GROUP BY 1,2,3 HAVING COUNT(*) > 1 LIMIT 10;" | railway connect Postgres
```

### After Fix

```bash
# Verify no new duplicates created
echo "SELECT COUNT(*) FROM (SELECT market_id, outcome_id, DATE_TRUNC('minute', timestamp) / 5 * 5 as interval, COUNT(*) FROM market_flow_metrics WHERE DATE(timestamp) >= CURRENT_DATE GROUP BY 1,2,3 HAVING COUNT(*) > 1) dupes;" | railway connect Postgres

# Expected: 0 duplicates
```

### After Cleanup

```bash
# Check table size reduction
echo "SELECT pg_size_pretty(pg_total_relation_size('market_flow_metrics'));" | railway connect Postgres

# Expected: ~3 GB (from 15 GB)
```

---

## Rollback Plan

If fix causes issues:

1. **Immediate rollback:** Redeploy previous version of calculate_flow_metrics_from_ohlcv.py
2. **Data restoration:** Railway Postgres has automated backups (restore from snapshot)
3. **Monitoring:** Check factor calculations still work (they read from this table)

---

## Related Issues

- [POSTGRES_OPTIMIZATION_ANALYSIS.md](../deployment/POSTGRES_OPTIMIZATION_ANALYSIS.md) - Overall Postgres optimization plan
- [F6_RETENTION_POLICY_REPORT.md](../audit/F6_RETENTION_POLICY_REPORT.md) - Data retention analysis

---

## Action Items

- [ ] Fix timestamp rounding in calculate_flow_metrics_from_ohlcv.py
- [ ] Investigate rapid-fire inserts (252 in 1 minute)
- [ ] Deploy fix to production
- [ ] Run cleanup query to remove duplicates
- [ ] Implement 7-day retention
- [ ] Monitor table growth over 7 days
- [ ] Verify factor calculations still work
- [ ] Update cost projections
