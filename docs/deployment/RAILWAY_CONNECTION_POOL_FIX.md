# Railway Connection Pool Configuration Fix

## Problem
Database connection pool exhaustion causing:
- Mass connection resets (`Connection reset by peer`)
- Transaction failures (`unexpected EOF on client connection`)
- ~18 simultaneous connection drops every 30-40 seconds

**Root Cause**: Market ID canonicalization holds 30-35s transactions while 11 services each use 10+5 connections = ~165 total connections, exceeding Railway PostgreSQL limits (~50-100 total).

---

## Solution: Per-Service Connection Pool Tuning

### Default Configuration (Applies to Most Services)

Set these environment variables in Railway for **all services**:

```bash
DB_SYNC_POOL_SIZE=5
DB_SYNC_MAX_OVERFLOW=3
DB_POOL_RECYCLE_SECONDS=300
DB_POOL_TIMEOUT=60
```

**Impact**: Reduces connections from 15 per service to 8 per service (11 services × 8 = 88 total connections)

---

### Service-Specific Overrides (High-Traffic Services)

For services that need more connections, override with higher values:

#### Market Discovery Service
```bash
DB_SYNC_POOL_SIZE=10
DB_SYNC_MAX_OVERFLOW=5
```

**Reason**: Processes ~400 markets every 5 min, needs burst capacity for API calls + DB writes

---

#### Signal Generation Service
```bash
DB_SYNC_POOL_SIZE=8
DB_SYNC_MAX_OVERFLOW=4
```

**Reason**: Heavy read/write for signal calculations across multiple markets

---

### How to Apply in Railway

1. **Via Railway Dashboard**:
   - Go to Project → Service → Variables tab
   - Add/update the environment variables above
   - Click "Deploy" to restart with new settings

2. **Via Railway CLI**:
   ```bash
   # Set for all services (loop through service IDs)
   railway variables set DB_SYNC_POOL_SIZE=5
   railway variables set DB_SYNC_MAX_OVERFLOW=3
   railway variables set DB_POOL_RECYCLE_SECONDS=300
   railway variables set DB_POOL_TIMEOUT=60

   # Override for specific services
   railway variables set DB_SYNC_POOL_SIZE=10 --service=market-discovery
   railway variables set DB_SYNC_MAX_OVERFLOW=5 --service=market-discovery
   ```

---

## Verification

### Monitor Active Connections

```bash
# During production runtime, check that no service exceeds pool limits
watch -n 5 'psql $DATABASE_URL -c "SELECT count(*), application_name FROM pg_stat_activity WHERE application_name LIKE '\''polytrader%'\'' GROUP BY application_name ORDER BY count DESC"'
```

**Expected Output**:
```
 count | application_name
-------+------------------
    10 | polytrader:market_discovery  (within limit: 10+5)
     8 | polytrader:signal_generation (within limit: 8+4)
     5 | polytrader:api               (within limit: 5+3)
     5 | polytrader:orchestrator      (within limit: 5+3)
     ...
```

### Check for Connection Errors

```bash
# Monitor Railway logs for connection reset errors (should drop significantly)
railway logs --follow | grep -i "connection reset\|unexpected eof"
```

**Success Criteria**: <5 connection errors per hour (was ~180/hour before fix)

---

## Rollback Plan

If services experience connection timeouts after applying these settings:

1. **Immediate Mitigation**: Increase pool for affected service
   ```bash
   railway variables set DB_SYNC_POOL_SIZE=8 --service=<service-name>
   railway variables set DB_SYNC_MAX_OVERFLOW=4 --service=<service-name>
   ```

2. **Full Rollback**: Revert to previous defaults
   ```bash
   railway variables set DB_SYNC_POOL_SIZE=10
   railway variables set DB_SYNC_MAX_OVERFLOW=5
   ```

---

## Related Fixes

This connection pool tuning is **Phase 1** of the canonicalization fix. For complete resolution:

- **Phase 1**: Connection pool tuning (this document) ✅
- **Phase 2**: Batch canonicalization to reduce transaction duration (see `CANONICALIZATION_BATCH_FIX.md`)
- **Phase 3**: Background worker queue for async processing (future, if needed)

---

## References

- **Code**: `src/polytrader/data/storage/database.py` (lines 36-130)
- **Plan**: `/Users/florianschabus/.claude/plans/vast-marinating-mochi.md`
- **Impact Analysis**: See plan file for detailed impact on data freshness, trading, latency
