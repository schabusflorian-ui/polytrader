# Railway Quick Reference

One-page cheat sheet. For full details see [`docs/RAILWAY_OPERATIONS.md`](../RAILWAY_OPERATIONS.md).

---

## CLI Setup

```bash
# Railway CLI path (already installed)
/Users/florianschabus/.local/bin/railway login
/Users/florianschabus/.local/bin/railway link
```

## Check Service Status

```bash
railway status                    # All services
railway service paper-trading     # Switch to service context
railway logs                      # Logs for current service
```

## View Logs

```bash
railway logs --service paper-trading
railway logs --service data-collection
railway logs --service api

# Filter for errors
railway logs --service paper-trading | grep ERROR | tail -20

# Recent logs
railway logs --service paper-trading --since 1h
```

## Emergency Stop

```bash
# 1. Stop trading immediately
railway service paper-trading && railway scale 0

# 2. Stop data ingestion
railway service data-collection && railway scale 0
railway service orderbook-collection && railway scale 0

# 3. Keep api running (for investigation)
# 4. Keep backup services running (data safety)
```

## Resume After Stop

```bash
# 1. Start data collection FIRST (let data catch up)
railway service data-collection && railway scale 1

# 2. Wait 5-10 minutes for data freshness

# 3. Start trading
railway service paper-trading && railway scale 1
```

## Kill Switch (SQL)

```sql
-- Activate (halt all trading)
UPDATE kill_switch_state
SET is_active = TRUE, activated_at = NOW(),
    activated_by = 'operator', activation_reason = 'reason'
WHERE id = 1;

-- Check status
SELECT is_active, activated_at, activated_by, activation_reason
FROM kill_switch_state WHERE id = 1;

-- Deactivate (resume trading)
UPDATE kill_switch_state
SET is_active = FALSE, deactivated_at = NOW(), deactivated_by = 'operator'
WHERE id = 1;
```

## Database

```bash
railway connect postgres          # Interactive psql session

# Or direct connection
psql postgresql://...@metro.proxy.rlwy.net:54289/railway
```

## Redeploy a Service

```bash
# Option 1: Push to main (auto-deploys services with watchPatterns)
git push origin main

# Option 2: Manual redeploy via Railway Dashboard
# Service -> Deployments tab -> Redeploy
```

## Run Backtest Service

```bash
# backtest starts with 0 replicas — scale up to run
railway service backtest && railway scale 1

# Monitor progress
railway logs --service backtest

# Stop when done
railway service backtest && railway scale 0
```

## Key Constraints

| Constraint | Value | Why |
|-----------|-------|-----|
| LOG_LEVEL | WARNING (default) | 500 log/sec Railway limit |
| Pool recycle | 280s | Under 5-min proxy timeout |
| Restart retries | 3 max | Then stays down |
| Storage | Ephemeral | No local filesystem persistence |
| Deploy trigger | Push to main | For services with watchPatterns |
| Health checks | api + data-collection only | Workers have NONE |
