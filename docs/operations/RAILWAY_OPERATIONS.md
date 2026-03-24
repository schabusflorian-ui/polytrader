# Railway Operations Guide

Railway-specific operational procedures for polytrader.

## Architecture Overview

### Services

| Service | RAM | CPU | Replicas | Purpose |
|---------|-----|-----|----------|---------|
| `paper-trading` | 2GB | 1 | 1 | Trading orchestrator (11 agents) |
| `data-collection` | 768MB | 1 | 1 | OHLCV + market data ingestion |
| `api` | 3GB | 0.5 | 1 | FastAPI backend |
| `polytrader-factors` | 1.5GB | - | 1 | Factor calculation (15min/60min tiers) |
| `orderbook-collection` | 384MB | - | 1 | Orderbook snapshots |
| `insider-detection` | 768MB | - | 1 | Fresh wallet detection |
| `polytrader-whales` | 384MB | - | 1 | Whale position tracking |
| `whale-monitoring` | 384MB | - | 1 | Tiered whale monitoring |
| `polytrader-intelligence` | 384MB | - | 1 | Analytics service |
| `backup-daily` | - | - | 1 | Cron: daily at 02:00 UTC |
| `backup-weekly` | - | - | 1 | Cron: Sunday at 03:00 UTC |
| `backtest` | 8GB | 4 | **0** | On-demand strategy research |

**Critical**: All trading services run with `numReplicas = 1` to prevent duplicate orders. Leader election via Redis provides additional safety.

### Restart Policy

```
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 3
```

Services restart automatically on crash (up to 3 times). After 3 failures, the service stays down and requires manual intervention.

---

## Emergency Stop

### Scale to 0 Replicas (Immediate Stop)

**When**: Kill switch is unreachable, service is in a crash loop, or you need an immediate halt.

**Via Railway Dashboard**:
1. Go to the project in Railway dashboard
2. Select the service (e.g., `paper-trading`)
3. Go to **Settings** tab
4. Under **Scaling**, set **Replicas** to `0`
5. Click **Save** — service stops within seconds

**Via Railway CLI**:
```bash
# Install Railway CLI if needed: npm install -g @railway/cli
railway login
railway link  # Link to your project

# Scale specific service to 0
railway service paper-trading
railway scale 0
```

### Stop All Trading Services

To halt all trading-related activity:

1. Scale `paper-trading` to 0 (stops all agents)
2. Scale `data-collection` to 0 (stops data ingestion)
3. Scale `orderbook-collection` to 0
4. Keep `api` running (for monitoring/investigation)
5. Keep `backup-daily` and `backup-weekly` running (data safety)

### Resume After Emergency Stop

1. Investigate root cause in logs
2. Deactivate kill switch if it was activated
3. Scale `data-collection` back to 1 first (let data catch up)
4. Wait 5-10 minutes for data freshness
5. Scale `paper-trading` back to 1
6. Monitor logs for first 30 minutes

---

## Service Restart

### Restart a Specific Service

**Via Railway Dashboard**: Service -> **Deployments** tab -> Click **Redeploy** on latest deployment.

### Trigger a New Deploy

Push code changes to the connected branch (usually `main`):
```bash
git push origin main
```

Railway auto-deploys on push. Expected timeline: 2-5 minutes from push to live.

### Expected Startup Sequence

Each service follows this startup pattern:
1. **bootstrap-database.py** — Schema creation/repair (idempotent, uses advisory lock)
2. **run-migrations.py** — Apply pending SQL migrations
3. **Main process** — Start the actual service

Bootstrap uses advisory lock ID `8675309` — if another service is bootstrapping, subsequent services wait (up to 5 minutes).

### Verify Service Health

```bash
# API service
curl https://<api-url>/health/live

# Data collection (if exposed)
curl https://<data-url>:8001/health

# Check Railway dashboard for green status indicators
```

---

## Log Inspection

### View Live Logs

**Via Railway Dashboard**: Service -> **Logs** tab -> Live tail

### Search Logs for Errors

Look for these key log patterns:

| Pattern | Meaning |
|---------|---------|
| `kill_switch_activated` | Kill switch triggered |
| `reconciliation_mismatch` | Position sync issue |
| `signal_generation_skipped_kill_switch_active` | Trading halted by kill switch |
| `parameter_update_rejected_holdout` | Learning rejected bad parameters |
| `divergence_critical_findings` | Live/backtest divergence detected |
| `offline_optimization_triggered` | Agent needs re-optimization |
| `strategy_retirement_recommended` | Strategy performing badly |

### Log Level

Production log level is `WARNING` (not `INFO` or `DEBUG`). This prevents Railway's 500 log/sec rate limit from causing log drops. To temporarily enable more verbose logs:

1. Set `RAILWAY_LOG_LEVEL=info` in Railway service environment
2. Redeploy the service
3. Investigate the issue
4. **Set back to `WARNING`** when done — do not leave at INFO

---

## Database Operations

### Connection Pool

Each service manages its own connection pool:
- `pool_recycle = 280` seconds (under Railway's 5-minute timeout)
- Pool sizes vary by service (configured in `core/config.py`)

### Check Migration Status

```bash
# Connect to Railway PostgreSQL
railway connect postgres

# Check migration table
SELECT migration_name, status, applied_at
FROM _migrations
ORDER BY applied_at DESC
LIMIT 10;
```

### Run Migrations Manually

If a service fails during bootstrap:

```bash
# SSH into the service (if available) or use Railway CLI
railway run python deployment/railway/run-migrations.py
```

### Backup and Restore

**Verify backups are running**:
- Check Railway dashboard: `backup-daily` and `backup-weekly` services should show recent successful deployments

**Trigger manual backup**:
```bash
railway service backup-daily
railway redeploy
```

**Restore from backup**: See [OPERATIONAL_RUNBOOKS.md](OPERATIONAL_RUNBOOKS.md) for detailed restore procedures.

---

## Kill Switch Operations on Railway

### Activate Kill Switch

```sql
-- Connect to Railway PostgreSQL
UPDATE kill_switch_state
SET is_active = TRUE,
    activated_at = NOW(),
    activated_by = 'operator',
    activation_reason = 'Manual activation via Railway'
WHERE id = 1;
```

The kill switch monitor loop (runs every 10 seconds) will automatically:
1. Stop signal generation
2. Cancel all pending orders

### Check Kill Switch State

```sql
SELECT is_active, activated_at, activated_by, activation_reason,
       signal_generation_stopped, pending_orders_cancelled
FROM kill_switch_state
WHERE id = 1;
```

### Deactivate Kill Switch

```sql
UPDATE kill_switch_state
SET is_active = FALSE,
    deactivated_at = NOW(),
    deactivated_by = 'operator'
WHERE id = 1;
```

### Kill Switch Fail-Safe

If the database is unreachable, `is_active()` returns `TRUE` (halt trading). This means:
- Database outage = automatic trading halt
- No manual intervention needed for DB-down scenarios
- Trading resumes automatically when DB recovers and kill switch is not active

---

## Common Railway Issues

### Service Won't Start (Max Retries Exceeded)

**Symptom**: Service shows "Crashed" after 3 restart attempts.

**Investigation**:
1. Check logs for the error (Railway Dashboard -> Service -> Logs)
2. Common causes:
   - Database connection failure (check DB status)
   - Migration failure (check bootstrap logs)
   - OOM kill (check memory usage)
   - Code error (check latest commit)

**Resolution**:
1. Fix the root cause
2. Redeploy the service (Deployments -> Redeploy)

### Memory Limit Exceeded (OOM)

**Symptom**: Service killed with OOM error.

**Services most at risk**: `paper-trading` (2GB), `polytrader-factors` (1.5GB)

**Investigation**:
- Check if memory usage is trending up (memory leak)
- Check if a specific query or computation is memory-heavy

**Resolution**:
- Increase memory limit in railway.toml
- Or optimize the memory-heavy code path

### Database Proxy Timeout

**Symptom**: `Connection reset` or `SSL connection has been closed unexpectedly`

**Cause**: Connection held longer than Railway's 5-minute proxy timeout.

**Resolution**: Already mitigated via `pool_recycle = 280` (recycles connections every ~4.7 minutes). If still occurring, reduce to `pool_recycle = 180`.

### Build Failures

**Symptom**: Deployment fails during build phase.

**Common causes**:
- Pip dependency resolution failure
- Dockerfile syntax error
- Large binary files in commit

**Resolution**: Check build logs in Railway dashboard. Fix and re-push.

---

## Cost Management

### Current Resource Allocations

Total estimated resources across all services:
- RAM: ~10GB (across 12 services)
- CPU: ~3.5 vCPU
- PostgreSQL: Railway managed
- Redis: Railway managed

### Optimization Opportunities

- `backtest` service has `numReplicas = 0` — only scale up when needed for research
- `polytrader-intelligence` and whale services use minimal resources (384MB)
- Consider consolidating small services if Railway billing favors fewer instances

---

## Cross-References

- [railway.toml](../railway.toml) — Service configuration (source of truth)
- [LIVE_DEPLOYMENT_CHECKLIST.md](LIVE_DEPLOYMENT_CHECKLIST.md) — First live deployment workflow
- [OPERATIONAL_RUNBOOKS.md](OPERATIONAL_RUNBOOKS.md) — General operations
- [INCIDENT_RESPONSE_PLAYBOOK.md](INCIDENT_RESPONSE_PLAYBOOK.md) — Incident response
- [deployment/DEPLOY_AND_VALIDATE_RAILWAY.md](deployment/DEPLOY_AND_VALIDATE_RAILWAY.md) — Initial Railway deployment
