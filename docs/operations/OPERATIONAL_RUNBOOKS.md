# Operational Runbooks

**Purpose:** Step-by-step procedures for common operational tasks

**Last Updated:** 2026-02-08
**Status:** Phase 4.4 - Live Trading Preparation

---

## Overview

This document provides step-by-step runbooks for common operational tasks with the Polytrader system. Follow these procedures to safely perform routine operations.

**Document Structure:**
- Each runbook is standalone (can be followed independently)
- Prerequisites listed at the start
- Expected duration provided
- Rollback procedure included where applicable

---

## Table of Contents

1. [Starting Services](#runbook-1-starting-services)
2. [Stopping Services](#runbook-2-stopping-services)
3. [Deploying Updates](#runbook-3-deploying-updates)
4. [Rolling Back Deployments](#runbook-4-rolling-back-deployments)
5. [Running Database Migrations](#runbook-5-running-database-migrations)
6. [Manual Kill Switch Activation](#runbook-6-manual-kill-switch-activation)
7. [Manual Position Adjustment](#runbook-7-manual-position-adjustment)
8. [Reviewing Logs](#runbook-8-reviewing-logs)
9. [Checking System Health](#runbook-9-checking-system-health)
10. [Updating Safety Configuration](#runbook-10-updating-safety-configuration)

---

## Runbook 1: Starting Services

**Purpose:** Start all Polytrader services on Railway

**Duration:** 2-5 minutes

**Prerequisites:**
- Railway CLI installed and authenticated
- Access to Railway project
- All environment variables configured

### Steps

1. **Check current status:**
   ```bash
   railway status
   ```
   Expected: All services should show as "stopped" or "crashed"

2. **Start services in order:**

   Database is Railway-managed (no separate service to start).

   Start data services first (let data catch up before trading):
   ```bash
   railway service data-collection && railway scale 1
   railway service orderbook-collection && railway scale 1
   railway service api && railway scale 1
   ```

   Wait 5-10 minutes for data freshness, then start trading:
   ```bash
   railway service paper-trading && railway scale 1
   ```

   Start supporting services:
   ```bash
   railway service polytrader-factors && railway scale 1
   railway service polytrader-whales && railway scale 1
   railway service whale-monitoring && railway scale 1
   railway service polytrader-intelligence && railway scale 1
   railway service insider-detection && railway scale 1
   ```

3. **Verify services started:**
   ```bash
   railway status
   ```
   Expected: All services should show as "running" or "healthy"

4. **Check logs for errors:**
   ```bash
   railway logs --service paper-trading --num 50
   railway logs --service data-collection --num 50
   ```
   Expected: No ERROR or CRITICAL messages

5. **Verify database connectivity:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.data.storage.database import get_db; next(get_db()); print('DB connected')"
   ```
   Expected: "DB connected"

6. **Check API health:**
   ```bash
   curl https://your-api-domain.railway.app/health
   ```
   Expected: `{"status": "healthy"}`

### Verification

- [ ] All services running
- [ ] No error logs
- [ ] Database connected
- [ ] API responding

### Troubleshooting

**If services fail to start:**
- Check Railway dashboard for error messages
- Review environment variables: `railway vars`
- Check resource limits (memory, CPU)
- Review recent deployments for issues

---

## Runbook 2: Stopping Services

**Purpose:** Safely stop all Polytrader services

**Duration:** 1-2 minutes

**Prerequisites:**
- Railway CLI installed and authenticated
- Kill switch activated (to prevent new trades)

### Steps

1. **Activate kill switch first:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Scheduled maintenance', 'operator')"
   ```
   Wait 10 seconds for kill switch to take effect.

2. **Stop services in reverse order:**

   Stop trading first:
   ```bash
   railway service paper-trading && railway scale 0
   ```

   Stop supporting services:
   ```bash
   railway service polytrader-intelligence && railway scale 0
   railway service whale-monitoring && railway scale 0
   railway service polytrader-whales && railway scale 0
   railway service polytrader-factors && railway scale 0
   railway service insider-detection && railway scale 0
   ```

   Stop data services:
   ```bash
   railway service orderbook-collection && railway scale 0
   railway service data-collection && railway scale 0
   railway service api && railway scale 0
   ```

   Database is Railway-managed (no service to stop).

3. **Verify services stopped:**
   ```bash
   railway status
   ```
   Expected: All services should show as "stopped"

4. **Check for in-flight orders:**
   ```bash
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM orders WHERE status = 'pending';"
   ```
   Expected: 0 pending orders

### Verification

- [ ] All services stopped
- [ ] Kill switch activated
- [ ] No pending orders
- [ ] No active trades

### Troubleshooting

**If services won't stop:**
- Use Railway Dashboard to set replicas to 0
- Redeploy with an empty start command if needed
- Contact Railway support if services are stuck

---

## Runbook 3: Deploying Updates

**Purpose:** Deploy code updates to production

**Duration:** 5-10 minutes

**Prerequisites:**
- All tests passing locally
- Code reviewed (if team)
- Backup of current deployment (automatic with Railway)
- Deployment window scheduled (avoid high-activity periods)

### Steps

1. **Pre-deployment checklist:**
   - [ ] All tests pass: `pytest tests/ -v`
   - [ ] Linters pass: `ruff check src/`
   - [ ] Type checks pass: `mypy src/polytrader/safety/`
   - [ ] No critical TODOs: `rg "TODO|FIXME" src/`
   - [ ] Environment variables updated (if needed)

2. **Activate kill switch (if trading changes):**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Deployment in progress', 'operator')"
   ```

3. **Commit and push changes:**
   ```bash
   git add .
   git commit -m "feat: your change description"
   git push origin main
   ```

4. **Deploy to Railway:**
   Railway auto-deploys on push to main. Monitor deployment:
   ```bash
   railway status
   ```

   Migrations run automatically during service startup (bootstrap-database.py + run-migrations.py).
   No need for manual Alembic commands — we use plain SQL migrations in `migrations/`.

6. **Monitor deployment:**
   ```bash
   railway logs --service paper-trading --follow
   ```
   Watch for:
   - Service starting successfully
   - No ERROR or CRITICAL logs
   - "Application startup complete" message

7. **Smoke test:**
   ```bash
   # Test API health
   curl https://your-api-domain.railway.app/health

   # Test database connection
   railway run --service paper-trading -- python -c "from polytrader.data.storage.database import get_db; next(get_db()); print('DB OK')"

   # Test safety controls
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; print(get_safety_controls().get_safety_status(10000.0))"
   ```

8. **Deactivate kill switch (if activated):**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator')"
   ```

9. **Monitor for 30 minutes:**
   - Watch logs for errors
   - Check metrics dashboard
   - Verify trades resuming (if applicable)
   - Check PnL calculations

### Verification

- [ ] Deployment successful
- [ ] All services healthy
- [ ] No error logs
- [ ] Smoke tests pass
- [ ] Trading resumed (if applicable)

### Rollback Procedure

If deployment fails or issues detected:
1. **Immediately activate kill switch**
2. **Follow Runbook 4: Rolling Back Deployments**

### Troubleshooting

**If deployment fails:**
- Check Railway logs for build errors
- Verify environment variables: `railway vars`
- Check migration status: `SELECT * FROM _migrations ORDER BY applied_at DESC LIMIT 5;`
- Consider rollback if issues persist

---

## Runbook 4: Rolling Back Deployments

**Purpose:** Revert to previous stable version

**Duration:** 3-5 minutes

**Prerequisites:**
- Railway CLI installed
- Knowledge of stable version (commit hash or Railway deployment ID)

### Steps

1. **Activate kill switch immediately:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Rollback in progress', 'operator')"
   ```

2. **Identify stable version:**
   ```bash
   # Check recent deployments on Railway
   railway logs --service paper-trading | grep "deployment"

   # Or check Git history
   git log --oneline -10
   ```

3. **Rollback on Railway:**
   ```bash
   # Automatic rollback to previous deployment
   railway rollback

   # Or rollback to specific deployment ID
   railway rollback --deployment <deployment-id>
   ```

4. **Rollback database migrations (if needed):**
   We use plain SQL migrations, not Alembic. To check current state:
   ```sql
   SELECT migration_name, status, applied_at FROM _migrations ORDER BY applied_at DESC LIMIT 5;
   ```
   For rollbacks, manually apply the reverse SQL or restore from backup.

5. **Verify rollback:**
   ```bash
   railway status
   ```
   Expected: All services running

6. **Smoke test rolled-back version:**
   ```bash
   # Test API
   curl https://your-api-domain.railway.app/health

   # Test database
   railway run --service paper-trading -- python -c "from polytrader.data.storage.database import get_db; next(get_db()); print('DB OK')"
   ```

7. **Review logs:**
   ```bash
   railway logs --service paper-trading --num 100
   ```
   Expected: No errors, normal startup

8. **Deactivate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator')"
   ```

9. **Monitor for 1 hour:**
   - Watch for any issues
   - Verify trading resumes normally
   - Check PnL calculations

### Verification

- [ ] Rollback successful
- [ ] All services healthy
- [ ] Database migrations consistent
- [ ] No error logs
- [ ] Trading resumed

### Post-Rollback

- Document what went wrong
- Create issue for failed deployment
- Fix bugs before attempting deployment again
- Consider adding tests to prevent issue

---

## Runbook 5: Running Database Migrations

**Purpose:** Apply database schema changes

**Duration:** 2-10 minutes (depending on migration complexity)

**Prerequisites:**
- Migration files created and tested locally
- Database backup (automatic with Railway, verify)
- Low-traffic period (avoid during active trading)

### Steps

1. **Review pending migrations:**
   ```bash
   # Connect to database and check migration status
   railway connect postgres

   # In psql:
   SELECT migration_name, status, applied_at FROM _migrations ORDER BY applied_at DESC LIMIT 10;
   ```
   Compare with SQL files in `migrations/` directory to see what's pending.

2. **Backup database (precaution):**
   ```bash
   # Railway automatically backs up, but manual backup for safety
   pg_dump $DATABASE_URL > backup_$(date +%Y%m%d_%H%M%S).sql
   ```

3. **Test migration locally:**
   ```bash
   # Run the migration runner locally
   python deployment/railway/run-migrations.py

   # Verify schema
   psql $LOCAL_DATABASE_URL -c "\dt"
   ```

4. **Activate kill switch (for safety):**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Database migration', 'operator')"
   ```

5. **Run migration on production:**
   Migrations run automatically on service restart (via bootstrap + run-migrations.py).
   To trigger: redeploy any service from Railway Dashboard or push to main.

6. **Verify migration:**
   ```sql
   -- Check migration applied
   SELECT migration_name, status, applied_at FROM _migrations ORDER BY applied_at DESC LIMIT 5;

   -- Verify tables exist
   \dt

   -- Test basic queries
   SELECT COUNT(*) FROM <new_table>;
   ```

7. **Restart services:**
   ```bash
   railway restart
   ```

8. **Test application:**
   ```bash
   # Test API
   curl https://your-api-domain.railway.app/health

   # Test database queries through app
   railway logs --service paper-trading --num 50
   ```

9. **Deactivate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator')"
   ```

### Verification

- [ ] Migration applied successfully
- [ ] Database schema matches expected
- [ ] Application queries working
- [ ] No errors in logs

### Rollback Procedure

If migration fails:
```bash
# We don't use Alembic. Restore from backup instead:
psql $DATABASE_URL < backup_file.sql

# Then redeploy services from Railway Dashboard
```

### Troubleshooting

**If migration fails:**
- Review error message carefully
- Check for data type mismatches
- Verify constraints don't conflict with existing data
- Consider data migration script if needed

---

## Runbook 6: Manual Kill Switch Activation

**Purpose:** Immediately halt all trading

**Duration:** 1 minute

**Prerequisites:**
- Railway CLI access
- Authority to halt trading

### Steps

1. **Activate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Manual stop - <reason>', '<your-name>')"
   ```

2. **Verify kill switch active:**
   ```bash
   railway logs --service paper-trading | grep -i "kill_switch" | tail -5
   ```
   Expected: "Kill switch activated" message

3. **Check for pending orders:**
   ```bash
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM orders WHERE status = 'pending';"
   ```
   Expected: 0 (or close to 0, orders placed just before activation)

4. **Notify team:**
   - Post in Slack #trading channel
   - Mention reason for activation
   - Estimated downtime (if known)

5. **Monitor logs:**
   ```bash
   railway logs --service paper-trading --follow
   ```
   Verify no new trades being placed

### Deactivation

When safe to resume:
```bash
railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('<your-name>')"
```

---

## Runbook 7: Manual Position Adjustment

**Purpose:** Manually adjust positions in database (use with caution)

**Duration:** 5-10 minutes

**Prerequisites:**
- Understanding of position table schema
- Kill switch activated (prevent conflicts)
- Backup of positions table

### Steps

1. **Activate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Manual position adjustment', 'operator')"
   ```

2. **Backup positions table:**
   ```bash
   psql $DATABASE_URL -c "CREATE TABLE positions_backup AS SELECT * FROM positions;"
   ```

3. **Fetch current positions from API:**
   ```bash
   # Get positions from Polymarket API
   curl -H "Authorization: Bearer $POLYMARKET_API_KEY" \
     https://clob.polymarket.com/positions > api_positions.json
   ```

4. **Compare with database:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, quantity, avg_price FROM positions WHERE closed_at IS NULL;"
   ```

5. **Identify adjustments needed:**
   - Missing positions (add to database)
   - Incorrect quantities (update database)
   - Closed positions (set closed_at)

6. **Make adjustments:**
   ```sql
   -- Example: Update position quantity
   UPDATE positions
   SET quantity = 100.0
   WHERE market_id = '0x123' AND outcome_id = 'YES' AND closed_at IS NULL;

   -- Example: Close position
   UPDATE positions
   SET closed_at = NOW()
   WHERE market_id = '0x456' AND outcome_id = 'NO' AND closed_at IS NULL;

   -- Example: Add missing position
   INSERT INTO positions (market_id, outcome_id, quantity, avg_price, created_at)
   VALUES ('0x789', 'YES', 50.0, 0.55, NOW());
   ```

7. **Verify adjustments:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, quantity, avg_price FROM positions WHERE closed_at IS NULL;"
   ```

8. **Deactivate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator')"
   ```

9. **Monitor for 30 minutes:**
   - Verify PnL calculations correct
   - Check for position-related errors

### Verification

- [ ] Positions match API
- [ ] PnL calculations correct
- [ ] No position-related errors

### Rollback

If issues occur:
```sql
-- Restore from backup
DELETE FROM positions;
INSERT INTO positions SELECT * FROM positions_backup;
```

---

## Runbook 8: Reviewing Logs

**Purpose:** Search and analyze application logs

**Duration:** 5-15 minutes

### Common Log Queries

**Recent errors:**
```bash
railway logs --service paper-trading | grep -E "ERROR|CRITICAL" | tail -50
```

**Safety events:**
```bash
railway logs --service paper-trading | grep -E "kill_switch|circuit_breaker|safety_violation" | tail -20
```

**Recent trades:**
```bash
railway logs --service paper-trading | grep "order_submitted" | tail -10
```

**API errors:**
```bash
railway logs --service data-collection | grep "api_error" | tail -20
```

**Performance issues:**
```bash
railway logs --service paper-trading | grep -E "slow_query|timeout" | tail -20
```

### Log Analysis Tips

1. **Use structured logging fields:**
   - Logs are in structured format (JSON)
   - Can filter by specific fields

2. **Time-based filtering:**
   ```bash
   # Last 1 hour
   railway logs --service paper-trading --since 1h

   # Last 24 hours
   railway logs --service paper-trading --since 24h
   ```

3. **Export logs for analysis:**
   ```bash
   railway logs --service paper-trading --num 10000 > logs_export.txt
   ```

---

## Runbook 9: Checking System Health

**Purpose:** Verify overall system health

**Duration:** 5 minutes

### Health Check Steps

1. **Check service status:**
   ```bash
   railway status
   ```
   Expected: All services "running"

2. **Check API health:**
   ```bash
   curl https://your-api-domain.railway.app/health
   ```
   Expected: `{"status": "healthy"}`

3. **Check database connectivity:**
   ```bash
   psql $DATABASE_URL -c "SELECT 1;"
   ```
   Expected: "1"

4. **Check safety status:**
   ```bash
   railway logs --service paper-trading | grep "safety_status" | tail -1
   ```
   Expected: Kill switch inactive, circuit breaker not tripped

5. **Check recent trades:**
   ```bash
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM trades WHERE created_at > NOW() - INTERVAL '1 hour';"
   ```
   Expected: >0 if trading active

6. **Check PnL:**
   ```bash
   psql $DATABASE_URL -c "SELECT SUM(pnl) as daily_pnl FROM trades WHERE DATE(created_at) = CURRENT_DATE;"
   ```

7. **Check error rate:**
   ```bash
   railway logs --service paper-trading --num 1000 | grep -c "ERROR"
   ```
   Expected: <10 (low error rate)

---

## Runbook 10: Updating Safety Configuration

**Purpose:** Adjust safety limits without code changes

**Duration:** 5 minutes

**Prerequisites:**
- Understanding of risk implications
- Authority to change safety limits

### Steps

1. **Review current configuration:**
   ```python
   from polytrader.safety import SafetyConfig

   config = SafetyConfig.production()
   print(f"Max position per market: ${config.max_position_size_per_market}")
   print(f"Max daily drawdown: {config.max_daily_drawdown_pct:.1%}")
   print(f"Max orders per minute: {config.max_orders_per_minute}")
   ```

2. **Activate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Config update', 'operator')"
   ```

3. **Update configuration in code:**
   ```python
   # Edit src/polytrader/safety/config.py
   @classmethod
   def production(cls) -> SafetyConfig:
       return cls(
           max_position_size_per_market=100.0,  # Increased from 50
           max_daily_drawdown_pct=0.05,  # Relaxed from 0.03
           # ... other settings
       )
   ```

4. **Deploy updated configuration:**
   ```bash
   git add src/polytrader/safety/config.py
   git commit -m "config: update safety limits"
   git push origin main
   ```

5. **Wait for deployment:**
   ```bash
   railway status
   ```

6. **Verify new configuration:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import SafetyConfig; print(SafetyConfig.production())"
   ```

7. **Deactivate kill switch:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator')"
   ```

8. **Monitor for 1 hour:**
   - Verify new limits enforced
   - Check for violations
   - Monitor PnL impact

### Verification

- [ ] Configuration deployed
- [ ] New limits enforced
- [ ] No unexpected violations

---

## Quick Reference Commands

### Railway
```bash
# Check status
railway status

# Switch service context and view logs
railway service paper-trading
railway logs

# View logs for specific service (shorthand)
railway logs --service paper-trading

# Scale service up/down
railway service paper-trading && railway scale 1   # start
railway service paper-trading && railway scale 0   # stop

# Deploy (push to main triggers auto-deploy)
git push origin main
```

### Database
```bash
# Connect
psql $DATABASE_URL

# Run query
psql $DATABASE_URL -c "SELECT * FROM trades LIMIT 10;"

# Backup
pg_dump $DATABASE_URL > backup.sql

# Restore
psql $DATABASE_URL < backup.sql
```

### Safety Controls (via SQL — preferred method)
```sql
-- Activate kill switch
UPDATE kill_switch_state
SET is_active = TRUE, activated_at = NOW(),
    activated_by = 'operator', activation_reason = 'reason'
WHERE id = 1;

-- Deactivate kill switch
UPDATE kill_switch_state
SET is_active = FALSE, deactivated_at = NOW(), deactivated_by = 'operator'
WHERE id = 1;

-- Check kill switch status
SELECT is_active, activated_at, activated_by, activation_reason
FROM kill_switch_state WHERE id = 1;
```

---

## Additional Resources

- [Pre-Go-Live Checklist](PRE_GO_LIVE_CHECKLIST.md)
- [Incident Response Playbook](INCIDENT_RESPONSE_PLAYBOOK.md)
- [Railway Documentation](https://docs.railway.app/)
- [Polytrader Architecture](ARCHITECTURE.md)
