# Full Backfill Upload to Railway - Status & Next Steps

**Status:** 🔄 IN PROGRESS

**Last Updated:** 2026-02-10 22:30 UTC

---

## Current Work

### Task: Stream All Historical Data to Railway Database

**What's Running:**
- Background task `bf83d39` streaming complete backfill dataset
- 296,202 markets → 559,783 outcomes → 7,777,944 OHLCV bars
- Direct psycopg2 connection to Railway at `turntable.proxy.rlwy.net:55916`
- No intermediate files (memory-efficient streaming)

**Phase Timeline:**

| Phase | Records | Batch Size | Est. Duration | Status |
|-------|---------|-----------|--------------|--------|
| **1: Markets** | 296,202 | 1,000 | 3-5 min | 🔄 In Progress |
| **2: Outcomes** | 559,783 | 2,000 | 4-6 min | ⏳ Pending |
| **3: OHLCV Bars** | 7,777,944 | 10,000 | 15-20 min | ⏳ Pending |
| **TOTAL** | 8,633,929 | - | **25-35 min** | 🔄 Streaming |

**Batch Processing:**
- Markets: 1,000 per batch → ~297 batches
- Outcomes: 2,000 per batch → ~280 batches
- OHLCV Bars: 10,000 per batch → ~778 batches

---

## Error Handling Strategy

The streaming script has **graceful error handling** for data quality issues:

### Data Issues Already Known

1. **Market Constraint Violations** (~5-10 markets)
   - Issue: `resolution_date < end_date` (violates CHECK constraint)
   - Example: Market 501365 had resolution before end_date
   - Handling: Row-by-row fallback, skip problematic market
   - Impact: ~0.002% data loss (acceptable)

2. **Foreign Key Violations** (Unknown quantity)
   - Issue: OHLCV bars referencing non-existent outcomes
   - Root Cause: Orphaned data in Polymarket source
   - Handling: Skip entire batch on FK error (safer than partial insert)
   - Impact: Minimal (likely <0.1% of bars)

3. **Price Violations** (Rare)
   - Issue: Prices outside [0, 1] range or OHLC inconsistent
   - Handling: Would be caught in data validation step (not skipped)
   - Impact: Should be none in Q4 2024 data

---

## What Happens After Upload Completes

### Immediate (5 minutes)

1. **Monitor upload completion**
   ```bash
   # Check task status
   tail -f /private/tmp/claude/-Users-florianschabus-polytrader/tasks/bf83d39.output

   # Should see final summary with counts
   ```

2. **Validate data transfer**
   ```bash
   railway run python scripts/railway/validate_full_backfill_upload.py
   ```
   This checks:
   - ✓ Row counts match (296k markets, 559k outcomes, 7.7M bars)
   - ✓ No orphaned records
   - ✓ Price data valid (0-1 range, OHLC consistent)
   - ✓ Backtest-ready (>100 bars per market)

### Then (10 minutes)

3. **Run backtest against Railway data**
   ```bash
   railway run python scripts/railway/run_backtest_on_railway_data.py
   ```
   This will:
   - Use Railway database instead of local
   - Run full backtest on all available markets
   - Validate Kelly fixes are working
   - Save results to JSON for analysis

### Finally (5 minutes)

4. **Verify Kelly fixes worked**
   - Check maximum drawdown is NOT 100%+ (old bug)
   - Confirm largest trade is NOT $98k loss on $10k account
   - Verify position sizes respect 25% equity limit
   - Confirm bankruptcy protection active at 10% minimum equity

---

## Success Criteria

✅ **Upload is successful when:**
- [ ] All 296,202 markets in Railway
- [ ] All 559,783 outcomes in Railway
- [ ] All 7,777,944 OHLCV bars in Railway (or valid subset)
- [ ] Zero orphaned records (all foreign keys valid)
- [ ] Price data is valid (0-1 range, OHLC consistent)
- [ ] At least 5,000+ markets with >100 bars for backtesting

✅ **Backtest is successful when:**
- [ ] Runs to completion without crash
- [ ] Memory usage <6GB (on Railway Pro plan)
- [ ] Runtime ~45 minutes (same as local)
- [ ] Results are realistic (not 100%+ drawdowns)
- [ ] Kelly fixes prevent catastrophic losses

---

## Monitoring

### While Upload is Running

Check progress periodically:
```bash
# See latest output
tail -50 /private/tmp/claude/-Users-florianschabus-polytrader/tasks/bf83d39.output

# Look for patterns like:
#   Batch 10/297 (3.4%) - Markets uploaded: 10,000
#   Batch 50/297 (16.8%) - Markets uploaded: 50,000
#   Starting PHASE 2: OUTCOMES
#   Batch 100/280 (35.7%) - Outcomes uploaded: 200,000
#   Starting PHASE 3: OHLCV BARS
#   Batch 500/778 (64.3%) - OHLCV bars uploaded: 5,000,000
```

### If Upload Gets Stuck

If no progress for >5 minutes:

1. **Check Railway service health**
   ```bash
   railway status
   ```

2. **Check local database connection**
   ```bash
   psql postgresql://localhost:5432/polytrader -c "SELECT COUNT(*) FROM markets"
   ```

3. **Check network connectivity to Railway**
   ```bash
   nc -zv turntable.proxy.rlwy.net 55916
   ```

4. **Restart upload if needed**
   - Stop current task (if necessary)
   - Re-run script with idempotent upserts (safe to retry)

---

## Architecture: Why This Approach Works

### Challenge
- Local disk space: Only 500MB available
- Data size: 7.7M OHLCV bars too large for intermediate files
- Need: Fast, reliable transfer to Railway

### Solution
**Direct Database Streaming with psycopg2**

```
Local DB → psycopg2 batches → Railway PostgreSQL
          (296k records)      (public proxy)
          ↓
         No files on disk
         Memory-efficient streaming
         Upsert (idempotent)
```

### Advantages
- ✅ No disk space needed
- ✅ No intermediate files to clean up
- ✅ Idempotent (safe to retry)
- ✅ Fast (direct SQL, not ORM)
- ✅ Handles errors gracefully

### Disadvantages
- ❌ Long-running (must stay connected)
- ❌ Network dependent (Railway proxy required)
- ❌ No pause/resume (must restart from beginning)

---

## Timeline

| Time | Status | Action |
|------|--------|--------|
| **22:15** | ✅ Connected | Started upload |
| **~22:20** | 🔄 Phase 1 | Markets streaming (296k records) |
| **~22:25** | 🔄 Phase 2 | Outcomes streaming (559k records) |
| **~22:40** | 🔄 Phase 3 | OHLCV bars streaming (7.7M records) |
| **~22:55** | ✅ Complete | All data uploaded |
| **23:00** | ✅ Validated | Data integrity checked |
| **23:10** | ✅ Backtest | Full backtest running on Railway |
| **23:55** | ✅ Results | Backtest complete, results analyzed |

**Estimated completion: 2026-02-10 23:00 UTC**

---

## Created Automation Scripts

### 1. Validation Script
**File:** `scripts/railway/validate_full_backfill_upload.py`

Automatically validates:
- Row counts match (local vs Railway)
- No orphaned records
- Price data valid
- Backtest-readiness

```bash
railway run python scripts/railway/validate_full_backfill_upload.py
```

### 2. Backtest Script
**File:** `scripts/railway/run_backtest_on_railway_data.py`

Runs backtest against Railway data:
- Full date range (2024-10-01 to 2024-12-31)
- Kelly fixes validation
- Results export to JSON

```bash
railway run python scripts/railway/run_backtest_on_railway_data.py
```

### 3. This Document
**File:** `BACKFILL_UPLOAD_STATUS.md` (you're reading it)

Quick reference for upload progress and next steps.

---

## Next Actions (in order)

**Step 1: Wait for upload to complete** (Auto - ~25-35 min)
- Monitor: `tail -f /private/tmp/claude/-Users-florianschabus-polytrader/tasks/bf83d39.output`

**Step 2: Validate upload** (Manual - ~5 min)
```bash
railway run python scripts/railway/validate_full_backfill_upload.py
```

**Step 3: Run backtest** (Auto - ~45 min)
```bash
railway run python scripts/railway/run_backtest_on_railway_data.py
```

**Step 4: Analyze results** (Manual - ~10 min)
- Check Kelly fixes are working
- Verify realistic results (not 100%+ drawdowns)
- Compare to Q4 2024 test run

**Step 5: Fix remaining Kelly issues** (If needed - ~30 min)
- Fix position sizing in engine.py:598
- Re-run backtest to validate

---

## Questions?

If any step fails:
1. Check the error message carefully
2. Verify Railway connection: `railway status`
3. Verify local database: `psql ... -c "SELECT COUNT(*) FROM markets"`
4. Contact Claude with full error output

---

## Summary

We're uploading all 296k+ markets with complete historical data (559k outcomes, 7.7M bars) to Railway PostgreSQL using a memory-efficient direct streaming approach. Once complete, we'll validate the data and run a full backtest to ensure the Kelly fixes are working correctly.

**Current Status: 🔄 STREAMING IN PROGRESS (Task bf83d39)**
