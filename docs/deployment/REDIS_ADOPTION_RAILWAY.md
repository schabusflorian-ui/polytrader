# Redis Adoption for Railway - Step-by-Step Guide

**Context:** This is Phase 1 of the memory optimization plan. Expected savings: $10-15/month (conservative).

**Prerequisites:**
- ✅ Redis-Q233 is running on Railway
- ✅ Services already have fallback code (`get_cache()` in `core/cache.py`)

---

## Day 1: Low-Risk Services (6-hour monitoring)

### Services to Enable
1. **api** (3GB → expect 2.85GB)
2. **factor-calculation** (1.5GB → expect 1.35GB)
3. **polytrader-intelligence** (384MB → expect 300MB)

### Steps for Each Service

1. Go to Railway dashboard → Select service
2. Navigate to **Variables** tab
3. Add new environment variable:
   ```
   CACHE_TYPE=redis
   ```
4. Click **Deploy** (service will redeploy automatically)
5. Wait 2-3 minutes for service to restart

### Verification (for each service)

**Check logs** (Railway logs viewer):
```
# Look for this SUCCESS message:
redis_cache_initialized

# FAIL if you see this:
redis_fallback_to_memory
```

**For API service only** - Check health endpoint:
```bash
curl https://your-api-domain.railway.app/health/cache
```

Expected response:
```json
{
  "healthy": true,
  "type": "redis",
  "stats": {
    "connected_clients": 3,
    "used_memory": "25M",
    "keyspace_hits": 100,
    "keyspace_misses": 20
  }
}
```

### Monitor for 6 Hours

- Check Railway metrics: Memory should drop by 100-150MB per service
- Check logs: No `redis_fallback_to_memory` errors
- API: Verify `/health/live` still returns 200 OK
- Factor-calculation: Check logs for `factor_tier1_run` and `factor_tier2_run` (should continue normally)

### Rollback If Needed (per service)

1. Go to service → Variables
2. Change `CACHE_TYPE=redis` to `CACHE_TYPE=memory`
3. Redeploy
4. Service falls back to in-memory cache (no data loss)

---

## Day 2: Medium-Risk Services (12-hour monitoring)

### Services to Enable
1. **data-collection** (768MB → expect 650MB)
2. **orderbook-collection** (384MB → expect 300MB)
3. **insider-detection** (768MB → expect 650MB)
4. **polytrader-whales** (384MB → expect 300MB)
5. **whale-monitoring** (384MB → expect 300MB)

### Steps
Same as Day 1 (add `CACHE_TYPE=redis` via Railway dashboard)

### Verification
- Check logs for `redis_cache_initialized`
- No `redis_fallback_to_memory` errors
- Data collection: Verify `ohlcv_collection_completed` and `orderbook_collection_completed` events continue
- Whale services: Verify `whale_positions_updated` events continue

### Monitor for 12 Hours
- Railway metrics: Memory reduction across all services
- No service restarts or errors
- Data continues flowing (check database row counts)

---

## Day 3: Critical Service (24-hour monitoring)

### Service to Enable
1. **paper-trading** (trading loop) (2GB → expect 1.85GB)

⚠️ **CRITICAL**: This is the live trading service. Monitor VERY closely.

### Steps
1. **Before enabling**: Note current signal generation count
   ```sql
   SELECT COUNT(*) FROM signals WHERE created_at > NOW() - INTERVAL '1 hour';
   ```
2. Add `CACHE_TYPE=redis` to paper-trading service
3. Deploy and watch logs in real-time

### Verification (Critical)

**Immediate checks (first 15 minutes):**
- Service starts successfully
- Logs show `redis_cache_initialized`
- Trading loop cycles continue (look for `trading_loop_cycle_completed`)
- Signal generation continues (look for `signal_generation_sync` events)

**First hour checks:**
```sql
-- Verify signals are still being generated
SELECT COUNT(*) FROM signals WHERE created_at > NOW() - INTERVAL '1 hour';
-- Should be similar to pre-deployment count

-- Check for any errors
SELECT * FROM logs WHERE level = 'ERROR' AND timestamp > NOW() - INTERVAL '1 hour';
```

**Monitor for 24 hours:**
- Signal generation rate unchanged
- Trade execution continues (if any trades planned)
- No latency spikes in `signal_generation_sync` (should stay <2s)
- Memory drops by ~150MB in Railway metrics

### Immediate Rollback If:
- Signal generation stops
- Trading loop cycles fail
- Any ERROR logs related to cache
- Latency increases significantly

**Rollback procedure (< 5 minutes):**
1. Set `CACHE_TYPE=memory` in Railway dashboard
2. Redeploy immediately
3. Verify service recovers

---

## Day 3 EOD: Measure Actual Savings

### Check Railway Billing Dashboard

1. Go to Railway → Project → Usage
2. Compare memory usage (GB-minutes) for:
   - **Before**: Last 3 days average
   - **After**: Current day

### Calculate Savings

```
Example calculation:
- api: 3GB → 2.85GB = 150MB saved × 43,200 min/month = 6,480 GB-min
- Cost: 6,480 × $0.000231 = $1.50/month per service
- Total 9 services: ~$10-15/month saved
```

### Adjust Expectations

If actual savings are lower:
- Services may not have been using full cache
- In-memory cache was already small
- Redis overhead may offset some savings

If actual savings are higher:
- In-memory caches were larger than expected
- Good news - continue!

---

## Verification Checklist

After all services are on Redis (Day 3 EOD):

- [ ] All 9 services show `redis_cache_initialized` in logs
- [ ] No `redis_fallback_to_memory` errors
- [ ] API `/health/cache` returns `"type": "redis"`
- [ ] Data collection services still writing to database
- [ ] Paper-trading still generating signals
- [ ] Railway memory metrics show reduction for all services
- [ ] No service restarts or OOM errors
- [ ] Actual savings documented (compare billing before/after)

---

## Troubleshooting

### Redis Connection Failed

**Error:** `redis_connection_failed` or `redis_fallback_to_memory`

**Possible causes:**
1. Redis-Q233 not running
2. Wrong Redis credentials
3. Network connectivity issue

**Fix:**
```bash
# Check if Redis is running in Railway dashboard
# Verify environment variables are set:
echo $REDISHOST
echo $REDISPORT
echo $REDIS_PASSWORD

# If missing, Railway should auto-inject these
# Check Redis service → Variables → "Reference these variables"
```

### High Cache Miss Rate

**Symptom:** `/health/cache` shows `keyspace_hits < keyspace_misses`

**Cause:** Cache is too small or TTL too short

**Fix:** This is expected initially (cold cache). After 1 hour, hit rate should be >60%.

### Service Won't Start

**Error:** Service crashes on startup with Redis errors

**Immediate fix:**
1. Remove `CACHE_TYPE=redis` variable
2. Redeploy (service will use in-memory cache)
3. Investigate Redis connectivity issue

---

## Next Steps

After Phase 1 is complete and verified:
- **Phase 2**: Implement data retention (Days 4-10) - This requires code deployment
- **Phase 3**: Right-size service allocations (Days 11-14)
- **Phase 4**: Check TimescaleDB availability (Days 15-21)

---

## References

- [REDIS_DEPLOYMENT.md](../REDIS_DEPLOYMENT.md) - Original deployment guide
- [src/polytrader/core/cache.py](../../src/polytrader/core/cache.py) - Cache abstraction implementation
- [Plan](/Users/florianschabus/.claude/plans/indexed-hopping-lemur.md) - Full optimization plan
