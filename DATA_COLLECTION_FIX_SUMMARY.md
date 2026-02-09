# Data Collection Fix Summary - February 9, 2026

## 🚨 Critical Bug: SQL Errors Preventing All Data Collection

### The Problem

**NO DATA WAS BEING COLLECTED** due to SQL errors in the orderbook tier collection queries.

### Root Cause

PostgreSQL requires that when using `SELECT DISTINCT`, any columns used in `ORDER BY` must also appear in the `SELECT` list.

**Broken SQL (Tier 1 & 2):**
```sql
SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id
FROM markets m
JOIN outcomes o ON o.market_id = m.id
WHERE m.status = 'open'
ORDER BY m.volume_24h DESC  -- ❌ ERROR: volume_24h not in SELECT!
```

**PostgreSQL Error:**
```
for SELECT DISTINCT, ORDER BY expressions must appear in select list
LINE 8: ORDER BY m.volume_24h DESC
```

### Impact

This SQL error caused:
- ❌ **Tier 1 orderbook collection FAILED** (line 461)
- ❌ **Tier 2 orderbook collection FAILED** (line 490)
- ❌ **Tier 3 orderbook collection FAILED** (line 516)
- ❌ **OHLCV collection likely impacted** (dependent on orderbook subscriptions)
- ❌ **Zero data written to database**
- ⚠️ **Only `subscription_stale` warnings in logs** (monitoring was working, but no data flowing)

### The Fix

**File**: `scripts/core/start/start_unified_collection.py`

**Changes:**

1. **Tier 1** (line 452): Added `m.volume_24h` to SELECT
   ```sql
   SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.volume_24h
   ORDER BY m.volume_24h DESC
   ```

2. **Tier 2** (line 481): Added `m.volume_24h` to SELECT
   ```sql
   SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.volume_24h
   ORDER BY m.volume_24h DESC
   ```

3. **Tier 3** (line 509): Added `s.created_at` to SELECT
   ```sql
   SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, s.created_at
   ORDER BY s.created_at DESC
   ```

### Timeline

| Time | Event |
|------|-------|
| 08:48 | Agent deployment (migration 056) succeeded |
| 08:59 | Service restarted with startup script fix |
| 09:00 | Migration warnings allowed, service started |
| 09:50 | SQL errors discovered in logs - **data collection broken** |
| 10:15 | SQL fixes committed and pushed to Railway |
| 10:20 | Railway redeploying with fixes |

---

## ✅ How to Verify the Fix

### Wait 5-10 Minutes After Deployment

Railway needs time to:
1. Pull new code from GitHub
2. Rebuild the container
3. Restart the service
4. Run bootstrap + migrations
5. Start data collection

### Check 1: Verify No SQL Errors in Logs

```bash
railway logs --service data-collection | grep -i "tier.*collection_error"
```

**Before Fix:**
```
tier1_collection_error error=(psycopg2.errors.InvalidColumnReference...
tier2_collection_error error=(psycopg2.errors.InvalidColumnReference...
```

**After Fix:**
```
(No output - errors are gone!)
```

### Check 2: Verify Data Collection Started

```bash
railway logs --service data-collection | grep -E "(Tiered orderbook collector started|OHLCV collector starting)"
```

**Expected:**
```
Tiered orderbook collector started
OHLCV collector starting with 500 markets
```

### Check 3: Check Database for New Data

**Via Railway Dashboard SQL Query:**
```sql
-- Check if NEW data appeared in last 5 minutes
SELECT
    'OHLCV (last 5 min)' as metric,
    COUNT(*) as count,
    MAX(timestamp) as latest
FROM ohlcv_bars
WHERE timestamp > NOW() - INTERVAL '5 minutes'

UNION ALL

SELECT
    'Orderbooks (last 5 min)',
    COUNT(*),
    MAX(timestamp)
FROM orderbook_snapshots
WHERE timestamp > NOW() - INTERVAL '5 minutes';
```

**Expected Results (after 10+ minutes):**
- OHLCV: 20-100+ bars
- Orderbooks: 10-50+ snapshots
- Latest: Within last 1-2 minutes

### Check 4: Run Database Snapshot Script

Once deployed:
```bash
railway run -s data-collection python scripts/railway/database_snapshot.py
```

**Expected Output:**
```
📊 MARKET DISCOVERY
  Total markets: 100+
  Updated in last hour: 50+

📈 OHLCV DATA
  Collected in last 15 min: 50+

📖 ORDERBOOK SNAPSHOTS
  Collected in last 15 min: 20+

⏰ DATA FRESHNESS
  Latest OHLCV: 2 minutes ago
  Latest orderbook: 1 minute ago

✅ HEALTH SUMMARY
  OHLCV Collection       ✅ ACTIVE
  Orderbook Collection   ✅ ACTIVE
```

---

## 🔍 What Was Misleading

### Symptom: Service Appeared to be Running

The logs showed:
- ✅ Bootstrap completed
- ✅ Migrations completed
- ✅ Service started
- ✅ OHLCV collector found 500 markets
- ✅ Orderbook collector started
- ✅ 100+ WebSocket subscriptions active
- ✅ Monitoring running (subscription_stale warnings)

### But Actual Problem: Immediate Crash After Startup

The orderbook collectors **crashed immediately** with SQL errors when trying to fetch markets, but the service kept running (just monitoring, no collection).

The `subscription_stale` warnings made it look like things were working, but they were actually just the monitoring system detecting that subscriptions existed but had no data.

---

## 📚 Lessons Learned

### 1. **SQL Query Testing is Critical**

The `SELECT DISTINCT ... ORDER BY` pattern needs to be tested with PostgreSQL specifically. This works fine in SQLite but fails in PostgreSQL.

### 2. **Error Logging Needs Visibility**

The SQL errors were buried in the logs. We should:
- Add startup health checks
- Fail fast if collectors can't start
- Send critical errors to a dedicated alert channel

### 3. **Database Validation is Essential**

Just because a service is "running" doesn't mean data is flowing. Always verify:
- ✅ Service logs show actual data collection (not just subscriptions)
- ✅ Database receives new records
- ✅ Timestamps are recent (< 5 minutes)

### 4. **Monitoring vs Collection**

The monitoring system (pipeline_monitor) worked perfectly - it detected stale subscriptions. But the collection system was broken. These are separate concerns.

---

## 🚀 Next Steps

### Immediate (Next 15 Minutes)

1. **Wait for Railway redeploy** (~5 minutes)
2. **Check logs for SQL errors** (should be gone)
3. **Verify data collection started** (look for "Tiered orderbook collector started")
4. **Wait 10 minutes for data accumulation**

### Short-Term (Next Hour)

1. **Run database snapshot** to verify data is accumulating
2. **Check data freshness** (latest records should be < 5 min old)
3. **Monitor for any new errors**
4. **Verify all 11 agents are still deployed**

### Long-Term (Next Day)

1. **Review 24-hour data volume** (should have 10K+ OHLCV bars)
2. **Check agent readiness** (need historical data for signals)
3. **Plan trading loop** (agents are deployed but dormant)
4. **Add startup health checks** (prevent silent failures)

---

## 📋 Files Changed

### Modified

- **`scripts/core/start/start_unified_collection.py`**
  - Line 452: Fixed Tier 1 SQL query
  - Line 481: Fixed Tier 2 SQL query
  - Line 509: Fixed Tier 3 SQL query

### Created

- **`DATA_COLLECTION_FIX_SUMMARY.md`** (this file)
- **`scripts/railway/database_snapshot.py`** (verification tool)
- **`HOW_TO_VERIFY_DATA_COLLECTION.md`** (verification guide)

---

## 🎯 Success Criteria

The fix is successful when:

- ✅ **No SQL errors in logs** (tier1/2/3_collection_error gone)
- ✅ **OHLCV data flowing** (new bars every 5 minutes)
- ✅ **Orderbook snapshots flowing** (new snapshots every 5-10 minutes)
- ✅ **Database showing recent data** (timestamps < 5 minutes old)
- ✅ **All 11 agents still deployed** (no impact on agent deployment)
- ✅ **Monitoring still active** (subscription_stale warnings are OK!)

---

## 🆘 If Data Still Not Flowing

After waiting 15+ minutes post-deploy:

1. **Check for new errors:**
   ```bash
   railway logs --service data-collection | tail -100 | grep -i error
   ```

2. **Verify service restarted:**
   ```bash
   railway logs --service data-collection | grep "Starting data collection"
   ```

3. **Check deployment status:**
   ```bash
   railway status
   ```

4. **Manual trigger if needed:**
   - Go to Railway dashboard
   - Force redeploy the service
   - Wait 5 minutes and check again

---

**Status**: 🔄 **FIX DEPLOYED - Awaiting Railway Redeploy**

Check back in 10-15 minutes to verify data is flowing!
