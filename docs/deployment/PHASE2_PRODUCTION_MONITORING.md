# Phase 2: Production Monitoring & Validation Checklist

**Deployment Date**: 2026-02-24
**Commits**: `660fb25` (integration), `4dd1307` (validation)
**Status**: 🟡 **MONITORING IN PROGRESS**

---

## Quick Start: Monitor Production Now

### 1. Watch Railway Logs (Live)
```bash
# Stream all logs
railway logs --follow

# Filter for batch upsert events
railway logs --follow | grep -E "(batch_upsert|canonicalize_batch|market_discovery)"

# Filter for errors only
railway logs --follow | grep -E "(ERROR|batch_upsert_failed)"
```

### 2. Check Recent Batch Upserts
```bash
# See if batch processing is happening
railway logs | grep "batch_upsert_complete" | tail -20

# Check batch sizes
railway logs | grep "batch_upsert_complete" | jq '.markets_upserted'

# Look for any batch failures
railway logs | grep "batch_upsert_failed"
```

### 3. Monitor Discovery Cycle Time
```bash
# Check discovery completion times
railway logs | grep "market_discovery_completed" | tail -10

# Extract duration (should be <60s now, was 250s timeout)
railway logs | grep "market_discovery_completed" | jq '{synced: .synced_count, duration: .total_fetched}'
```

---

## Validation Checklist

### ✅ Step 1: Verify Deployment (5 minutes)

**Check 1: Commits Deployed**
```bash
# Verify latest commit on Railway matches GitHub
railway status
git log --oneline -3
```

**Expected**:
- ✅ Railway shows latest commit: `4dd1307` or later
- ✅ Build succeeded, deployment active

**Check 2: Services Running**
```bash
# Check all services healthy
railway ps
```

**Expected**:
- ✅ All services in "RUNNING" state
- ✅ No recent crashes or restarts

---

### ✅ Step 2: Monitor Batch Processing (15 minutes)

**Check 3: Batch Upsert Events**
```bash
# Count batch upsert events in last hour
railway logs --since 1h | grep -c "batch_upsert_complete"
```

**Expected**:
- ✅ At least 1-2 `batch_upsert_complete` events (discovery runs every 5-15 min)
- ✅ `markets_upserted` count matches batch size (typically 50-100)

**Example Good Log**:
```json
{
  "event": "batch_upsert_complete",
  "markets_upserted": 87,
  "offset": 0,
  "timestamp": "2026-02-24T16:30:45Z",
  "level": "info"
}
```

**Check 4: Batch Canonicalization**
```bash
# Check if markets are being batch-canonicalized
railway logs --since 1h | grep "canonicalize_batch_complete"
```

**Expected**:
- ✅ `canonicalize_batch_complete` events appear when hex markets discovered
- ✅ `batch_size` shows number of markets canonicalized together
- ✅ `canonicalized_count` equals `batch_size` (100% success)

**Example Good Log**:
```json
{
  "event": "canonicalize_batch_complete",
  "batch_size": 5,
  "canonicalized_count": 5,
  "timestamp": "2026-02-24T16:30:48Z",
  "level": "info"
}
```

**Check 5: No Batch Failures**
```bash
# Look for batch failures (should be rare/zero)
railway logs --since 1h | grep "batch_upsert_failed"
```

**Expected**:
- ✅ **ZERO** `batch_upsert_failed` events (or very rare)
- ⚠️ If failures found, check error message and verify fallback worked

**If Failures Found**:
```bash
# Check fallback is working (individual upserts after batch failure)
railway logs --since 1h | grep -A 20 "batch_upsert_failed"
```

**Expected Fallback Behavior**:
- ✅ `market_upsert_failed` or `market_synced` events follow batch failure
- ✅ Markets still get processed (just slower)

---

### ✅ Step 3: Validate Performance (30 minutes)

**Check 6: Discovery Cycle Time**
```bash
# Extract discovery cycle durations
railway logs --since 1h | grep "market_discovery_completed" | jq '{synced: .synced_count, skipped: .skipped_count, fetched: .total_fetched}'
```

**Expected**:
- ✅ Discovery completes (no timeout errors)
- ✅ `total_fetched` shows markets processed
- ⚠️ Cycle time <60s (was timing out at 250s before)

**Metric**: Time between `market_discovery_started` and `market_discovery_completed`

**Check 7: Transaction Duration**
```bash
# Look for canonicalize_batch_start and _complete to measure duration
railway logs --since 1h | grep -E "(canonicalize_batch_start|canonicalize_batch_complete)"
```

**Expected**:
- ✅ Time between start/complete events is 5-10 seconds for batch
- ✅ Much faster than 30-35s per market (old behavior)

**Check 8: Connection Pool Health**
```bash
# Check for connection pool exhaustion errors
railway logs --since 1h | grep -i "connection"
railway logs --since 1h | grep -E "(pool|Connection reset|EOF on client connection)"
```

**Expected**:
- ✅ **ZERO** "Connection reset by peer" errors
- ✅ **ZERO** "unexpected EOF on client connection" errors
- ✅ **ZERO** connection pool exhaustion messages

---

### ✅ Step 4: Verify Data Integrity (10 minutes)

**Check 9: Market Aliases Created**

Run this SQL query in Railway database:
```sql
-- Check recent market aliases from batch canonicalization
SELECT
    canonical_market_id,
    alias_id,
    alias_type,
    created_at
FROM market_aliases
WHERE created_at > NOW() - INTERVAL '1 hour'
  AND alias_type IN ('gamma_id', 'condition_id')
ORDER BY created_at DESC
LIMIT 20;
```

**Expected**:
- ✅ Aliases created with `alias_type = 'gamma_id'` (hex → numeric mapping)
- ✅ `canonical_market_id` is numeric, `alias_id` is hex (0x...)
- ✅ Recent `created_at` timestamps

**Check 10: Markets Canonicalized Successfully**

```sql
-- Verify no markets stuck with hex IDs and _canon_ slug
SELECT
    id,
    slug,
    question,
    updated_at
FROM markets
WHERE slug LIKE '%_canon_%'
  AND updated_at > NOW() - INTERVAL '1 hour'
LIMIT 10;
```

**Expected**:
- ✅ **ZERO rows** (all markets should have slugs restored after canonicalization)
- ⚠️ If rows found, canonicalization batch may have failed mid-process

**Check 11: Hex Markets Cleaned Up**

```sql
-- Check for old hex-based market IDs (should be deleted after canonicalization)
SELECT COUNT(*)
FROM markets
WHERE id LIKE '0x%'
  AND condition_id IS NOT NULL
  AND condition_id != id;
```

**Expected**:
- ✅ Count is **low or zero** (hex markets should be canonicalized to numeric)
- ℹ️ Some hex markets may legitimately exist if not yet canonicalized

---

### ✅ Step 5: Monitor ERROR Logs (15 minutes)

**Check 12: Overall ERROR Count**
```bash
# Count ERROR logs in last hour
railway logs --since 1h | grep -c '"level":"error"'

# Compare to baseline (before Phase 2)
# Expected: Should drop by ~80% after Kelly fix + faster transactions
```

**Expected**:
- ✅ ERROR count significantly lower than before Phase 2
- ✅ No new ERROR types introduced by batch processing

**Check 13: Kelly Optimizer Logs**
```bash
# Verify Kelly logs now at INFO level (not ERROR)
railway logs --since 1h | grep "covariance_matrix_singular" | jq '.level'
```

**Expected**:
- ✅ `level: "info"` (not `"error"` or `"critical"`)
- ✅ Kelly warnings no longer inflating ERROR count

**Check 14: Market Sync Errors**
```bash
# Check for market sync failures
railway logs --since 1h | grep "market_sync_failed"
```

**Expected**:
- ✅ Low count (some failures are normal for invalid API data)
- ✅ No increase compared to pre-Phase 2 baseline

---

## Success Criteria Summary

| Metric | Target | Status | Notes |
|--------|--------|--------|-------|
| **Batch upserts happening** | ✅ Yes | ⬜ | `batch_upsert_complete` logs appear |
| **Batch failures** | ✅ Zero/rare | ⬜ | `batch_upsert_failed` absent or <1% |
| **Discovery cycle time** | ✅ <60s | ⬜ | Was 250s timeout before |
| **Canonicalization time** | ✅ 5-10s | ⬜ | For batches of 5-10 markets |
| **Connection pool errors** | ✅ Zero | ⬜ | No "Connection reset" errors |
| **ERROR log count** | ✅ -80% | ⬜ | Kelly fix + faster transactions |
| **Market aliases created** | ✅ Yes | ⬜ | Hex → numeric mappings exist |
| **Slugs restored** | ✅ Yes | ⬜ | No `_canon_` slugs remain |
| **Trading unaffected** | ✅ Yes | ⬜ | No increase in trade failures |

---

## Troubleshooting Guide

### Issue: No `batch_upsert_complete` Logs

**Possible Causes**:
1. Discovery not running (check scheduler)
2. No new markets to discover
3. All markets already exist (incremental mode skipping)

**Debug**:
```bash
# Check if discovery is running
railway logs | grep "market_discovery_started"

# Check last discovery result
railway logs | grep "market_discovery_completed" | tail -1 | jq
```

---

### Issue: High `batch_upsert_failed` Rate

**Possible Causes**:
1. Database constraint violations
2. Connection timeouts
3. Invalid market data

**Debug**:
```bash
# Get full error details
railway logs | grep "batch_upsert_failed" | jq '.error'

# Check if fallback is working
railway logs | grep -A 30 "batch_upsert_failed"
```

**Action**: If >10% of batches failing, consider:
- Rollback with `batch_canonicalize=False`
- Investigate specific error types
- Check database health

---

### Issue: Discovery Still Timing Out

**Possible Causes**:
1. Batch processing slower than expected
2. Other bottlenecks in discovery (not canonicalization)
3. Database connection issues

**Debug**:
```bash
# Check where time is spent
railway logs | grep -E "(discovery_step_|batch_upsert)"

# Look for slow queries
railway logs | grep "slow_query"
```

**Action**:
- Profile discovery steps to identify bottleneck
- Check if outcome processing is slow
- Consider Phase 3 (async worker) if batching not enough

---

### Issue: Markets with `_canon_` Slugs Remain

**Possible Causes**:
1. Batch canonicalization failed mid-process
2. Transaction rolled back before slug restoration

**Debug**:
```sql
-- Find affected markets
SELECT id, slug, condition_id, updated_at
FROM markets
WHERE slug LIKE '%_canon_%'
ORDER BY updated_at DESC;
```

**Action**:
```sql
-- Manually restore slugs (if needed)
UPDATE markets m
SET slug = ma.original_slug
FROM (
    SELECT canonical_market_id, alias_id
    FROM market_aliases
    WHERE alias_type = 'condition_id'
) ma
WHERE m.id = ma.canonical_market_id
  AND m.slug LIKE '%_canon_%';
```

---

## Rollback Plan

### Option 1: Quick Rollback (Emergency)
```bash
# Revert both integration commits
git revert 4dd1307 660fb25
git push origin main

# Railway auto-deploys reverted code
```

**Impact**: Returns to pre-Phase 2 behavior (slower but stable)

---

### Option 2: Gradual Rollback (Disable Batch Canonicalization)

Edit `market_discovery.py` line 567:
```python
# Change:
db_markets = market_repo.upsert_batch(markets_only, batch_canonicalize=True)

# To:
db_markets = market_repo.upsert_batch(markets_only, batch_canonicalize=False)
```

**Impact**: Keeps batch upserts but disables batch canonicalization (safer)

---

### Option 3: Continue Monitoring

If issues are minor:
- Monitor for 24-48 hours
- Collect metrics for analysis
- Tune batch size if needed
- Proceed to Phase 3 if needed

---

## Next Steps After Validation

### If Phase 2 Succeeds (24-48 hours stable)
- ✅ Mark Phase 2 as **COMPLETE**
- ✅ Update plan document status
- ✅ Monitor for 1 week
- 🎯 Phase 3 (async worker) **OPTIONAL** - only if scaling beyond current volumes

### If Phase 2 Has Issues
- ⚠️ Investigate root cause
- ⚠️ Tune batch size or parameters
- ⚠️ Consider rollback if critical
- 📋 Plan Phase 3 implementation if architectural change needed

---

## Monitoring Commands Reference

### Real-Time Monitoring
```bash
# Watch batch processing live
railway logs --follow | grep -E "(batch_upsert_complete|canonicalize_batch)"

# Watch for errors
railway logs --follow | grep '"level":"error"'

# Watch discovery cycles
railway logs --follow | grep "market_discovery"
```

### Historical Analysis
```bash
# Last hour batch summary
railway logs --since 1h | grep "batch_upsert_complete" | jq -s 'length'

# Average batch size
railway logs --since 1h | grep "batch_upsert_complete" | jq '.markets_upserted' | awk '{sum+=$1; count++} END {print sum/count}'

# Error rate
railway logs --since 1h | grep -c '"level":"error"'
```

### Database Queries
```sql
-- Recent canonicalizations
SELECT COUNT(*) as canonicalized_today
FROM market_aliases
WHERE created_at > NOW() - INTERVAL '24 hours'
  AND alias_type = 'gamma_id';

-- Connection pool usage
SELECT count(*), state, application_name
FROM pg_stat_activity
GROUP BY state, application_name
ORDER BY count DESC;

-- Slow queries
SELECT query, mean_exec_time, calls
FROM pg_stat_statements
WHERE query LIKE '%UPDATE%market%'
ORDER BY mean_exec_time DESC
LIMIT 10;
```

---

**Last Updated**: 2026-02-24
**Monitoring Period**: 24-48 hours minimum
**Contact**: Check Railway dashboard or logs for issues