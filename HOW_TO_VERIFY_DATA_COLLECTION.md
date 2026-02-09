# How to Verify Data Collection is Working

After deploying agents and fixing the startup script, here's how to verify everything is working correctly.

---

## Method 1: Database Snapshot Script (Recommended)

We created a comprehensive snapshot script that shows all data collection metrics.

### Run via Railway CLI

```bash
railway run -s data-collection python scripts/railway/database_snapshot.py
```

**Note**: This must run FROM within the Railway environment, not locally. If the above doesn't work:

### Run via Railway Dashboard

1. Go to Railway dashboard: https://railway.app
2. Select your project: `sublime-learning`
3. Select service: `data-collection`
4. Go to "Variables" tab
5. Click "Raw Editor"
6. Copy the `DATABASE_URL` value
7. Go back to your terminal and run:

```bash
# Set the DATABASE_URL locally (temporary)
export DATABASE_URL="<paste-value-here>"

# Run the snapshot
python scripts/railway/database_snapshot.py
```

### What the Snapshot Shows

- ✅ **Market Discovery**: Total markets, recently updated markets, top markets by volume
- ✅ **OHLCV Data**: Total price bars, recent collection rate, most active markets
- ✅ **Orderbook Snapshots**: Total snapshots, recent collection rate, coverage
- ✅ **Data Freshness**: How recent is the latest data (minutes ago)
- ✅ **Agent Status**: All 11 deployed agents with capital and strategy counts
- ✅ **Health Summary**: Overall system health status

---

## Method 2: Quick Database Check (SQL)

If you have direct database access:

```sql
-- Check markets
SELECT COUNT(*) as total_markets FROM markets;
SELECT COUNT(*) as recent_markets FROM markets WHERE updated_at > NOW() - INTERVAL '1 hour';

-- Check OHLCV data
SELECT COUNT(*) as total_bars FROM ohlcv_bars;
SELECT COUNT(*) as recent_bars FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '15 minutes';
SELECT MAX(timestamp) as latest_bar FROM ohlcv_bars;

-- Check orderbook data
SELECT COUNT(*) as total_snapshots FROM orderbook_snapshots;
SELECT COUNT(*) as recent_snapshots FROM orderbook_snapshots WHERE timestamp > NOW() - INTERVAL '15 minutes';
SELECT MAX(timestamp) as latest_snapshot FROM orderbook_snapshots;

-- Check agents
SELECT agent_name, lifecycle_stage, deployment_mode, allocated_capital
FROM agent_deployment_state
ORDER BY agent_name;
```

---

## Method 3: Railway Logs Analysis

### Check Service Startup

```bash
railway logs --service data-collection | grep -E "UNIFIED DATA COLLECTION|Starting data collection"
```

Look for:
```
UNIFIED DATA COLLECTION SERVICE
  OHLCV limit: 500 markets
  Orderbook limit: 200/300 tiered
  Min liquidity: $500
```

### Check Active Subscriptions

```bash
railway logs --service data-collection | grep -i "subscribed" | tail -20
```

Look for messages about WebSocket subscriptions being established.

### Check for Stale Warnings (Normal)

```bash
railway logs --service data-collection | grep "subscription_stale" | tail -10
```

**Note**: `subscription_stale` warnings are NORMAL for low-volume markets. Don't worry unless ALL subscriptions go stale.

---

## Method 4: Via Python (Local with Railway Connection)

```python
import os
import psycopg2

# Get DATABASE_URL from Railway dashboard
db_url = "postgresql://..."  # Replace with your Railway DATABASE_URL

conn = psycopg2.connect(db_url)
cur = conn.cursor()

# Quick stats
cur.execute("SELECT COUNT(*) FROM markets")
print(f"Markets: {cur.fetchone()[0]}")

cur.execute("SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '15 minutes'")
print(f"Recent OHLCV bars (15 min): {cur.fetchone()[0]}")

cur.execute("SELECT COUNT(*) FROM orderbook_snapshots WHERE timestamp > NOW() - INTERVAL '15 minutes'")
print(f"Recent orderbook snapshots (15 min): {cur.fetchone()[0]}")

cur.execute("SELECT COUNT(*) FROM agent_deployment_state")
print(f"Deployed agents: {cur.fetchone()[0]}")

cur.close()
conn.close()
```

---

## Expected Results (Healthy System)

### After 15 Minutes of Running

- **Markets**: 50-200+ markets discovered
- **OHLCV Bars**: 100-500+ bars collected (depends on active markets)
- **Orderbook Snapshots**: 50-200+ snapshots (tiered collection)
- **Agents**: 11 agents deployed in PAPER mode
- **Latest Data**: Within last 5-10 minutes

### After 1 Hour of Running

- **Markets**: 100-300+ markets
- **OHLCV Bars**: 1,000-5,000+ bars
- **Orderbook Snapshots**: 500-2,000+ snapshots
- **Agents**: 11 agents ready (still waiting for signals)
- **Latest Data**: Within last 5 minutes

### After 24 Hours of Running

- **Markets**: 200-500+ markets
- **OHLCV Bars**: 50,000-200,000+ bars
- **Orderbook Snapshots**: 10,000-50,000+ snapshots
- **Agents**: May start generating signals if enough data accumulated
- **Latest Data**: Continuous (within last minute)

---

## Troubleshooting

### No Recent Data (Last 15 Minutes)

**Possible Causes:**
1. Service just started (wait 5-10 minutes for first collection cycle)
2. Market discovery hasn't run yet (runs every 15 minutes)
3. No active markets meet liquidity threshold ($500+ min)
4. WebSocket connection issues

**Check:**
```bash
railway logs --service data-collection | tail -100 | grep -i error
```

### Only Stale Subscription Warnings

**This is NORMAL**! Many markets have low trading activity. As long as:
- NOT all subscriptions are stale
- Some fresh data appearing in last 15-30 minutes
- No connection errors in logs

**System is healthy** - just monitoring quiet markets.

### No Agents Showing

**Check deployment:**
```bash
railway logs --service data-collection | grep "056_deploy_week5_agents"
```

Should show: `"Running: 056_deploy_week5_agents.sql... OK"`

If not found:
- Migration 056 didn't run
- Check migrations completed successfully
- May need to re-run deployment

---

## Quick Health Check Checklist

- [ ] Service started successfully (check logs for "Starting data collection")
- [ ] Markets discovered (run snapshot script or query `markets` table)
- [ ] OHLCV data collecting (check `ohlcv_bars` for recent timestamp)
- [ ] Orderbook data collecting (check `orderbook_snapshots` for recent timestamp)
- [ ] All 11 agents deployed (query `agent_deployment_state`)
- [ ] No critical errors in logs (warnings about stale subs are OK)
- [ ] Latest data within acceptable window (< 15 minutes)

---

## Get Help

If something doesn't look right:

1. **Check Railway logs** for errors:
   ```bash
   railway logs --service data-collection --tail 100 | grep -i error
   ```

2. **Run the snapshot script** to see full picture:
   ```bash
   python scripts/railway/database_snapshot.py
   ```

3. **Verify startup sequence**:
   ```bash
   railway logs | grep -E "(Bootstrap|Migration|Starting data collection)"
   ```

   Should show all 3 steps completing.

---

## Next Steps After Verification

Once you confirm data collection is working:

1. **Monitor for 24 hours** - Let data accumulate
2. **Check agent readiness** - Agents need historical data before generating signals
3. **Review performance** - Check logs for any issues
4. **Plan signal generation** - Create trading loop to actually use the agents

Remember: **Agents are deployed but dormant** until a trading loop loads them and starts generating signals!
