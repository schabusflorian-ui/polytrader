# Flow Metrics Bug Fix - Deployment Guide

**Date:** 2026-02-24
**Bug:** [BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md](../bugs/BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md)
**Severity:** P0 - CRITICAL
**Cost Impact:** $20-25/month savings

---

## Summary of Changes

Fixed timestamp rounding bug causing 33x data bloat in `market_flow_metrics` table.

### Files Modified

1. **[scripts/analysis/calculate_flow_metrics_from_ohlcv.py](../../scripts/analysis/calculate_flow_metrics_from_ohlcv.py)**
   - Added `round_to_interval()` function
   - Fixed timestamp generation to round to 5-minute boundaries
   - Prevents duplicate rows from bypassing UNIQUE constraint

2. **[src/polytrader/analytics/factors/flow_tracker.py](../../src/polytrader/analytics/factors/flow_tracker.py)**
   - Added `round_to_interval()` function
   - Fixed `calculate_and_store_flow_metrics()` to use rounded timestamps
   - Fixed early return path in case of no trades

---

## What Changed

### Before (Buggy Code)

```python
# In calculate_flow_metrics_from_ohlcv.py:139
return {
    "market_id": market_id,
    "outcome_id": outcome_id,
    "timestamp": datetime.now(timezone.utc).replace(tzinfo=None),  # ❌ Not rounded!
    # ...
}
```

**Problem:** Each script run creates a different timestamp (e.g., `10:23:45.123456`), bypassing the UNIQUE constraint on `(market_id, outcome_id, timestamp)`.

**Result:** 252 duplicate rows for the same market within 1 minute, 2.8M rows/day instead of 84K.

### After (Fixed Code)

```python
# Added helper function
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

# In calculate_flow_metrics_from_ohlcv.py
rounded_timestamp = round_to_interval(
    datetime.now(timezone.utc),
    interval_minutes
).replace(tzinfo=None)

return {
    "market_id": market_id,
    "outcome_id": outcome_id,
    "timestamp": rounded_timestamp,  # ✅ Rounded to 5-minute boundary
    # ...
}
```

**Result:** All script runs within the same 5-minute interval generate the same timestamp (e.g., `10:20:00.000000`), triggering the ON CONFLICT clause and preventing duplicates.

---

## Trading Impact Analysis

### ✅ NO IMPACT on Trading Logic

**Why it's safe:**

1. **Read path unchanged:**
   Factor calculations use [flow_tracker.py:200-218](../../src/polytrader/analytics/factors/flow_tracker.py#L200-L218):
   ```python
   SELECT flow_imbalance
   FROM market_flow_metrics
   WHERE market_id = :market_id
     AND outcome_id = :outcome_id
     AND timestamp >= :cutoff_time
   ORDER BY timestamp DESC
   LIMIT 1
   ```
   This query just gets the MOST RECENT row. With duplicates, it randomly picked one of 252 identical rows. After the fix, it picks the single correctly-timestamped row.

2. **Data values identical:**
   All duplicate rows had the same `flow_imbalance` value because they were calculated from the same OHLCV data. The fix doesn't change the calculation logic, only the timestamp.

3. **No breaking changes:**
   - Table schema unchanged
   - Column types unchanged
   - Index structure unchanged
   - Query patterns unchanged

4. **Strategies using flow_imbalance_factor:**
   - whale_following_enhanced
   - predictive_orderflow_strategy
   - information_flow_strategy
   - market_data strategies
   - All 19 files using this factor continue to work identically

---

## Deployment Steps

### Step 1: Deploy Code Fix (Immediate)

```bash
# Verify changes
git status
git diff scripts/analysis/calculate_flow_metrics_from_ohlcv.py
git diff src/polytrader/analytics/factors/flow_tracker.py

# Commit fix
git add scripts/analysis/calculate_flow_metrics_from_ohlcv.py
git add src/polytrader/analytics/factors/flow_tracker.py
git add docs/bugs/BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md
git add docs/deployment/POSTGRES_OPTIMIZATION_ANALYSIS.md
git add docs/deployment/FLOW_METRICS_BUG_FIX_DEPLOYMENT.md

git commit -m "fix(critical): prevent 33x data bloat in market_flow_metrics

- Round timestamps to 5-minute intervals to prevent duplicate rows
- Fixes 2.8M rows/day → 84K rows/day (33x reduction)
- Saves $20-25/month in Postgres costs
- NO trading impact - read logic unchanged

Bug: docs/bugs/BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md"

git push origin main
```

**Expected result:** Railway auto-deploys to `whale-monitoring` service (watches `scripts/analysis/*.py`)

### Step 2: Verify Fix Working (Wait 10 minutes)

```bash
# Check for new duplicates (should be ZERO)
echo "
SELECT market_id, outcome_id, DATE_TRUNC('minute', timestamp) as interval, COUNT(*) as dupes
FROM market_flow_metrics
WHERE DATE(timestamp) >= CURRENT_DATE
GROUP BY market_id, outcome_id, DATE_TRUNC('minute', timestamp)
HAVING COUNT(*) > 1
LIMIT 10;
" | railway connect Postgres

# Expected: 0 rows (no duplicates)
```

### Step 3: Clean Up Existing Duplicates (Reclaim 12 GB)

**⚠️ IMPORTANT: Only run after verifying Step 2 shows zero new duplicates!**

```sql
-- Backup first (optional but recommended)
-- Railway Postgres has automated backups, but you can create a manual snapshot in Railway dashboard

-- Delete all duplicate rows, keeping only the most recent one per 5-minute interval
WITH ranked AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY
                   market_id,
                   outcome_id,
                   -- Group by 5-minute intervals
                   DATE_TRUNC('hour', timestamp) +
                   INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
               ORDER BY timestamp DESC, id DESC  -- Keep most recent
           ) as rn
    FROM market_flow_metrics
)
DELETE FROM market_flow_metrics
WHERE id IN (SELECT id FROM ranked WHERE rn > 1);

-- This may take 5-15 minutes
-- Expected: Delete ~19 million rows (95% of table)
```

**Run cleanup:**

```bash
# Execute cleanup
echo "
WITH ranked AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY
                   market_id,
                   outcome_id,
                   DATE_TRUNC('hour', timestamp) +
                   INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
               ORDER BY timestamp DESC, id DESC
           ) as rn
    FROM market_flow_metrics
)
DELETE FROM market_flow_metrics
WHERE id IN (SELECT id FROM ranked WHERE rn > 1);
" | railway connect Postgres
```

### Step 4: Verify Cleanup Success

```bash
# Check table size reduction
echo "SELECT pg_size_pretty(pg_total_relation_size('market_flow_metrics')) as size;" | railway connect Postgres
# Expected: ~3 GB (down from 15 GB)

# Check row count
echo "SELECT COUNT(*) as total_rows FROM market_flow_metrics;" | railway connect Postgres
# Expected: ~1.5M rows (down from 20M)

# Verify no duplicates remain
echo "
SELECT COUNT(*) as duplicate_intervals FROM (
    SELECT market_id, outcome_id, DATE_TRUNC('minute', timestamp)
    FROM market_flow_metrics
    GROUP BY market_id, outcome_id, DATE_TRUNC('minute', timestamp)
    HAVING COUNT(*) > 1
) dupes;
" | railway connect Postgres
# Expected: 0
```

### Step 5: Monitor for 24 Hours

```bash
# Daily check: Verify row growth is normal
echo "
SELECT DATE(timestamp) as date, COUNT(*) as rows
FROM market_flow_metrics
WHERE timestamp >= NOW() - INTERVAL '7 days'
GROUP BY DATE(timestamp)
ORDER BY date DESC;
" | railway connect Postgres

# Expected growth: ~84K rows/day (not 2.8M)
```

### Step 6: Verify Trading Unaffected

```bash
# Check signal generation logs
railway logs --service "trading loop" | grep -E "signal_generated|flow_imbalance" | tail -20

# Expected: Normal signal generation, no errors
```

---

## Rollback Plan

If issues arise (unlikely):

### 1. Revert Code Changes

```bash
git revert HEAD
git push origin main
```

### 2. Restore Data (if cleanup caused issues)

Railway Postgres has automated backups:
1. Go to Railway dashboard → Postgres service
2. Click "Backups" tab
3. Restore from snapshot before cleanup

---

## Expected Cost Savings

### Immediate (After Cleanup)

| Metric | Before | After | Savings |
|--------|--------|-------|---------|
| **Table size** | 15 GB | 3 GB | 12 GB |
| **Monthly cost** | ~$12/month | ~$2.40/month | **$9.60/month** |

### Long-term (Prevents Regrowth)

Without fix:
- 2.8M rows/day × 30 days = 84M rows/month
- At current growth: +60 GB/month = +$48/month

With fix:
- 84K rows/day × 30 days = 2.5M rows/month
- Stable at ~3 GB = $2.40/month

**Total savings: $9.60 immediate + $48 prevented growth = $57.60/month**

---

## Follow-up Tasks

After successful deployment:

1. **Implement 7-day retention** (see [POSTGRES_OPTIMIZATION_ANALYSIS.md](POSTGRES_OPTIMIZATION_ANALYSIS.md))
   - Prevents table from growing beyond 7 days × 84K = 588K rows
   - Maintains stable 2-3 GB size
   - Additional $1-2/month savings

2. **Investigate duplicate root cause**
   - Why were there 252 inserts in 1 minute?
   - Check whale-monitoring scheduler logs
   - Potential scheduler bug or rapid-fire loop

3. **Update monitoring**
   - Add alert if `market_flow_metrics` grows >5M rows
   - Dashboard showing daily row counts

---

## Verification Checklist

- [ ] Code deployed to production
- [ ] Zero new duplicates in last 10 minutes
- [ ] Cleanup SQL executed successfully
- [ ] Table size reduced to ~3 GB
- [ ] Row count reduced to ~1.5M
- [ ] No duplicate intervals remain
- [ ] Daily row growth normalized to ~84K
- [ ] Trading signals generating normally
- [ ] No errors in whale-monitoring logs
- [ ] No errors in trading loop logs
- [ ] Postgres cost reduction visible in Railway billing

---

## Contact

If issues arise during deployment:
- Check logs: `railway logs --service "whale-monitoring"`
- Check status: `railway service status`
- Emergency rollback: `git revert HEAD && git push`
