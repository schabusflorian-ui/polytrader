# Incident Response Playbook

**Purpose:** Procedures for responding to production incidents

**Last Updated:** 2026-02-08
**Status:** Phase 4.4 - Live Trading Preparation

---

## Overview

This playbook defines procedures for responding to production incidents with the Polytrader system. Follow these procedures to minimize downtime, protect capital, and ensure safe recovery.

**Severity Levels:**
- **P0 (Critical):** Capital at risk, system down, data loss - Response time: <15 min
- **P1 (High):** Degraded performance, partial outage - Response time: <30 min
- **P2 (Medium):** Minor issues, no user impact - Response time: <2 hours
- **P3 (Low):** Cosmetic issues, feature requests - Response time: Best effort

---

## Incident Response Process

### 1. Detect

**How incidents are detected:**
- Automated alerts (PagerDuty, Slack, Email)
- User reports (if applicable)
- Monitoring dashboards (Grafana, Railway)
- Log analysis

### 2. Respond

**Initial Response (first 5 minutes):**
1. **Acknowledge the incident** (ack PagerDuty alert)
2. **Assess severity** (P0/P1/P2/P3)
3. **Notify team** (if P0 or P1)
4. **Open incident channel** (Slack #incidents or equivalent)

### 3. Mitigate

**Stop the bleeding:**
- For trading issues: Activate kill switch (see below)
- For API issues: Enable fallback/retry logic
- For database issues: Switch to read-only mode if possible
- For performance issues: Scale up resources

### 4. Investigate

**Root cause analysis:**
- Review logs (Railway logs, application logs)
- Check metrics (Grafana, Railway dashboard)
- Inspect database state
- Review recent deployments/changes

### 5. Resolve

**Fix the issue:**
- Deploy hotfix (if code issue)
- Adjust configuration (if config issue)
- Scale resources (if capacity issue)
- Rollback deployment (if recent deployment caused issue)

### 6. Document

**Post-incident:**
- Write incident report (what happened, why, how we fixed it)
- Create postmortem document (for P0/P1 incidents)
- Update runbooks/playbooks based on learnings
- Implement preventive measures

---

## Common Incidents

### INCIDENT 1: Kill Switch Activation

**Trigger:** Automated alert or manual activation due to unexpected behavior

**Severity:** P0 (Critical) - Trading halted

#### Symptoms
- Kill switch active in safety status
- No new trades being placed
- "Kill switch active" log messages

#### Immediate Actions (within 5 minutes)

1. **Verify kill switch is active:**
   ```bash
   railway logs --service paper-trading | grep -i "kill_switch"
   ```

2. **Check reason for activation:**
   ```python
   # If manual access available
   from polytrader.safety import get_safety_controls

   safety = get_safety_controls()
   if safety.is_kill_switch_active():
       print(f"Kill switch active: {safety.kill_switch_reason}")
       print(f"Activated at: {safety.kill_switch_activated_at}")
       print(f"Activated by: {safety.kill_switch_activated_by}")
   ```

3. **Review recent activity:**
   ```bash
   # Check last 100 log lines for errors
   railway logs --service paper-trading --num 100 | grep -E "ERROR|CRITICAL"

   # Check recent trades
   psql $DATABASE_URL -c "SELECT * FROM trades ORDER BY created_at DESC LIMIT 10;"
   ```

#### Investigation

1. **Determine root cause:**
   - Was it manual activation? (check logs for "activated_by")
   - Was it automated? (check for safety violations, circuit breaker trip)
   - Was there a bug? (check error logs)
   - Was there unexpected market behavior? (check recent signals)

2. **Check system health:**
   ```bash
   # Check all services
   railway status

   # Check database connectivity
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM markets;"

   # Check API connectivity
   curl https://gamma-api.polymarket.com/markets?limit=1
   ```

3. **Review positions:**
   ```bash
   # Check current positions
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, SUM(quantity) as total_qty, AVG(avg_price) as avg_price FROM positions WHERE closed_at IS NULL GROUP BY market_id, outcome_id;"

   # Calculate current exposure
   psql $DATABASE_URL -c "SELECT SUM(quantity * avg_price) as total_exposure FROM positions WHERE closed_at IS NULL;"
   ```

#### Resolution

**If issue resolved and safe to resume trading:**

1. **Deactivate kill switch:**
   ```python
   from polytrader.safety import get_safety_controls

   safety = get_safety_controls()
   safety.deactivate_kill_switch(authorized_by="operator_name")
   ```

   Or via Railway:
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().deactivate_kill_switch('operator_name')"
   ```

2. **Monitor for 30 minutes:**
   - Watch logs for normal activity
   - Verify trades resuming
   - Check safety status

3. **Document incident:**
   - Why was kill switch activated?
   - What was the root cause?
   - How was it resolved?
   - What preventive measures were taken?

**If issue NOT resolved:**
- Keep kill switch active
- Continue investigation
- Consider full system shutdown if capital at risk

---

### INCIDENT 2: Circuit Breaker Trip

**Trigger:** Drawdown exceeds configured threshold

**Severity:** P0 (Critical) - Trading halted due to losses

#### Symptoms
- Circuit breaker tripped in safety status
- "Circuit breaker tripped" log messages
- Trading halted
- Drawdown > configured limit (e.g., -5% daily, -10% weekly)

#### Immediate Actions

1. **Verify circuit breaker status:**
   ```bash
   railway logs --service paper-trading | grep -i "circuit_breaker"
   ```

2. **Check drawdown metrics:**
   ```python
   from polytrader.safety import get_safety_controls

   safety = get_safety_controls()
   portfolio_value = 10000.0  # Get from database
   metrics = safety.drawdown_monitor.get_drawdown_metrics(portfolio_value)

   print(f"Current value: ${metrics['current_value']:.2f}")
   print(f"All-time high: ${metrics['all_time_high']:.2f}")
   print(f"Drawdown from ATH: {metrics['drawdown_from_ath_pct']:.1%}")
   print(f"Daily drawdown: {metrics['daily_drawdown_pct']:.1%}")
   print(f"Weekly drawdown: {metrics['weekly_drawdown_pct']:.1%}")
   ```

3. **Calculate current PnL:**
   ```bash
   psql $DATABASE_URL -c "SELECT SUM(pnl) as total_pnl, COUNT(*) as num_trades FROM trades WHERE DATE(created_at) = CURRENT_DATE;"
   ```

#### Investigation

1. **Identify losing positions:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, quantity, avg_price, current_price, (current_price - avg_price) * quantity as unrealized_pnl FROM positions WHERE closed_at IS NULL ORDER BY unrealized_pnl ASC LIMIT 10;"
   ```

2. **Review recent trades:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, side, quantity, price, pnl FROM trades WHERE created_at > NOW() - INTERVAL '24 hours' ORDER BY pnl ASC LIMIT 20;"
   ```

3. **Check signal quality:**
   ```bash
   psql $DATABASE_URL -c "SELECT strategy, COUNT(*) as signals, AVG(confidence) as avg_confidence, AVG(strength) as avg_strength FROM signals WHERE created_at > NOW() - INTERVAL '24 hours' GROUP BY strategy ORDER BY signals DESC;"
   ```

4. **Review strategy performance:**
   ```bash
   psql $DATABASE_URL -c "SELECT strategy, COUNT(*) as trades, SUM(pnl) as total_pnl, AVG(pnl) as avg_pnl, SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END)::float / COUNT(*) as win_rate FROM trades WHERE created_at > NOW() - INTERVAL '7 days' GROUP BY strategy ORDER BY total_pnl DESC;"
   ```

#### Resolution

**Assess situation:**
- Is drawdown due to temporary market volatility? (wait for recovery)
- Is drawdown due to strategy failure? (disable failing strategies)
- Is drawdown due to bug/error? (fix bug, consider rollback)

**Option 1: Wait for cooldown to expire**
- Circuit breaker has 60-minute cooldown by default
- After cooldown, circuit breaker can be manually reset
- Only reset if root cause understood and addressed

**Option 2: Manual reset (after cooldown)**
```python
from polytrader.safety import get_safety_controls

safety = get_safety_controls()
# This will fail if cooldown hasn't expired
safety.drawdown_monitor.manually_reset_circuit_breaker(authorized_by="operator_name")
```

**Option 3: Close losing positions**
- If specific positions causing losses, consider closing them
- Use manual order placement via Polymarket UI
- Update position tracking in database

**Prevention:**
- Review and adjust drawdown limits if too strict
- Improve strategy selection (disable low-IC strategies)
- Implement better risk management (tighter stops, smaller positions)

---

### INCIDENT 3: Position Sync Error

**Trigger:** Positions in database don't match Polymarket API

**Severity:** P0 (Critical) - Data integrity issue

#### Symptoms
- "Position sync error" alerts
- Positions in database don't match API
- Order fills not recorded
- PnL calculations incorrect

#### Immediate Actions

1. **Activate kill switch** (prevent further trades until sync resolved):
   ```python
   from polytrader.safety import get_safety_controls
   get_safety_controls().activate_kill_switch("Position sync error", "automated")
   ```

2. **Fetch current positions from API:**
   ```bash
   # Use Polymarket API to get actual positions
   curl -H "Authorization: Bearer $POLYMARKET_API_KEY" \
     https://clob.polymarket.com/positions
   ```

3. **Compare with database:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, outcome_id, quantity, avg_price FROM positions WHERE closed_at IS NULL ORDER BY market_id, outcome_id;"
   ```

#### Investigation

1. **Identify discrepancies:**
   - Missing positions (in API but not in DB)
   - Extra positions (in DB but not in API)
   - Quantity mismatches
   - Price mismatches

2. **Check order execution logs:**
   ```bash
   railway logs --service paper-trading | grep -E "order_submitted|order_filled|order_cancelled"
   ```

3. **Review recent trades:**
   ```bash
   psql $DATABASE_URL -c "SELECT * FROM trades WHERE created_at > NOW() - INTERVAL '24 hours' ORDER BY created_at DESC;"
   ```

#### Resolution

1. **Manual reconciliation:**
   - For each position in API, ensure it exists in database
   - For each position in database, verify it exists in API
   - Update database to match API (source of truth)

2. **Update positions script:**
   ```python
   # Example reconciliation script
   from polytrader.data.providers.polymarket.clob_client import CLOBClient
   from polytrader.data.storage.repositories import PositionRepository

   clob = CLOBClient()
   repo = PositionRepository()

   # Fetch from API
   api_positions = clob.get_positions()

   # Fetch from DB
   db_positions = repo.get_open_positions()

   # Compare and update
   # (Implementation depends on data structures)
   ```

3. **Restart services:**
   ```bash
   railway restart --service paper-trading
   ```

4. **Deactivate kill switch:**
   ```python
   from polytrader.safety import get_safety_controls
   get_safety_controls().deactivate_kill_switch("operator_name")
   ```

**Prevention:**
- Add position sync health check (run every 15 minutes)
- Alert on any discrepancies
- Implement automatic reconciliation
- Add order fill confirmation checks

---

### INCIDENT 4: API Outage

**Trigger:** Polymarket API returning errors or timing out

**Severity:** P1 (High) - Cannot trade, but capital not at immediate risk

#### Symptoms
- API requests failing
- "Connection timeout" or "500 Internal Server Error" logs
- No new market data being collected
- No new trades being placed

#### Immediate Actions

1. **Verify API outage:**
   ```bash
   # Test Gamma API
   curl https://gamma-api.polymarket.com/markets?limit=1

   # Test CLOB API
   curl https://clob.polymarket.com/ping
   ```

2. **Check Polymarket status page:**
   - https://status.polymarket.com (if exists)
   - https://twitter.com/Polymarket (for announcements)

3. **Enable fallback mode:**
   - If partial outage, use cached data
   - If full outage, activate kill switch to prevent trading on stale data

#### Investigation

1. **Determine scope:**
   - Is it Gamma API only? (market data)
   - Is it CLOB API only? (orderbook, trading)
   - Is it both? (full outage)
   - Is it network issue on our side? (test from local machine)

2. **Check rate limits:**
   ```bash
   railway logs --service data-collection | grep -i "rate limit"
   ```

3. **Review recent API calls:**
   ```bash
   railway logs --service data-collection | grep -E "api_call|api_error" | tail -50
   ```

#### Resolution

**If Polymarket outage:**
- Wait for Polymarket to resolve
- Monitor status page / Twitter
- Consider activating kill switch to prevent stale data trading

**If rate limit issue:**
- Reduce API call frequency
- Implement exponential backoff
- Review API usage patterns

**If network issue:**
- Check Railway network status
- Test from different network
- Contact Railway support if needed

**Prevention:**
- Implement circuit breaker for API calls
- Add API health check endpoint
- Cache market data more aggressively
- Implement fallback data sources (if available)

---

### INCIDENT 5: Database Connection Lost

**Trigger:** Database connection errors

**Severity:** P0 (Critical) - Cannot read/write data

#### Symptoms
- "Connection refused" or "Connection timeout" errors
- Database queries failing
- Services crashing
- "No connection to database" logs

#### Immediate Actions

1. **Check database status:**
   ```bash
   # Test connection
   psql $DATABASE_URL -c "SELECT 1;"

   # Check Railway database status
   railway status --service postgres
   ```

2. **Check connection pool:**
   ```bash
   railway logs --service paper-trading | grep -i "connection pool"
   ```

3. **Restart services if needed:**
   ```bash
   railway restart --service paper-trading
   railway restart --service data-collection
   ```

#### Investigation

1. **Check database logs:**
   ```bash
   railway logs --service postgres
   ```

2. **Check for too many connections:**
   ```bash
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM pg_stat_activity;"
   ```

3. **Check database disk space:**
   ```bash
   railway run --service postgres -- df -h
   ```

#### Resolution

**If database crashed:**
- Contact Railway support
- Consider promoting read replica (if exists)

**If connection pool exhausted:**
- Restart services to reset pool
- Increase connection pool size in config
- Investigate connection leaks in code

**If disk full:**
- Clean up old data (archive old trades, logs)
- Upgrade Railway plan for more storage

**Prevention:**
- Monitor database connection count
- Set up connection pool monitoring
- Implement connection retry logic
- Add database health check

---

### INCIDENT 6: High Slippage

**Trigger:** Execution prices significantly worse than expected

**Severity:** P1 (High) - Losing money on execution

#### Symptoms
- Average slippage > 50 basis points
- "High slippage" alerts
- Trades executing at worse prices than quoted
- Low fill rates

#### Immediate Actions

1. **Check recent trades:**
   ```bash
   psql $DATABASE_URL -c "SELECT market_id, side, price, slippage FROM trades WHERE created_at > NOW() - INTERVAL '1 hour' ORDER BY slippage DESC LIMIT 20;"
   ```

2. **Calculate average slippage:**
   ```bash
   psql $DATABASE_URL -c "SELECT AVG(slippage) as avg_slippage, MAX(slippage) as max_slippage FROM trades WHERE created_at > NOW() - INTERVAL '24 hours';"
   ```

3. **Reduce order sizes temporarily:**
   - Adjust max_order_size in SafetyConfig
   - Reduce position sizes

#### Investigation

1. **Check market liquidity:**
   - Are we trading in low-liquidity markets?
   - Are orderbooks thin?

2. **Check order timing:**
   - Are we trading during volatile periods?
   - Are signals stale (generating signals on old data)?

3. **Check execution logic:**
   - Are we using market orders? (consider limit orders)
   - Are we timing the market poorly?

#### Resolution

**Short-term:**
- Reduce position sizes
- Use limit orders instead of market orders
- Increase minimum liquidity requirements

**Long-term:**
- Implement smart order routing
- Add execution quality monitoring
- Improve signal timing
- Add slippage-based strategy scoring

---

## Escalation Path

### Level 1: On-Call Engineer
- **Response time:** 15 minutes
- **Authority:** Can restart services, activate kill switch, investigate issues
- **Escalate to Level 2 if:** Cannot resolve within 30 minutes, or issue requires code changes

### Level 2: Technical Lead
- **Response time:** 30 minutes (if escalated)
- **Authority:** Can deploy hotfixes, adjust configuration, authorize rollbacks
- **Escalate to Level 3 if:** Major capital loss, or issue requires architectural changes

### Level 3: CTO / System Owner
- **Response time:** 1 hour (if escalated)
- **Authority:** Final decision on major changes, capital allocation, system shutdown

---

## Post-Incident Review

After resolving any P0 or P1 incident, complete a postmortem:

### Postmortem Template

**Incident Summary:**
- Date/time of incident
- Duration
- Severity
- Impact (capital loss, downtime, etc.)

**Timeline:**
- Detection time
- Response time
- Mitigation time
- Resolution time

**Root Cause:**
- What caused the incident?
- Why did it happen?
- What allowed it to happen?

**Resolution:**
- What fixed the issue?
- Who fixed it?
- What tools/procedures were used?

**Lessons Learned:**
- What went well?
- What could be improved?
- What preventive measures can be implemented?

**Action Items:**
- [ ] Update runbooks/playbooks
- [ ] Fix bugs
- [ ] Add monitoring/alerts
- [ ] Improve documentation
- [ ] Train team on new procedures

---

## Emergency Contacts

**On-Call Engineer:** [Name / Phone / Slack]
**Technical Lead:** [Name / Phone / Slack]
**CTO / System Owner:** [Name / Phone / Slack]

**External Support:**
- Railway Support: support@railway.app
- Polymarket Support: support@polymarket.com
- Database Provider: [Contact info if not Railway]

---

## Quick Reference

### Activate Kill Switch
```bash
railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('reason', 'operator')"
```

### Check Safety Status
```bash
railway logs --service paper-trading | grep -E "kill_switch|circuit_breaker|safety_status"
```

### Check Recent Trades
```bash
psql $DATABASE_URL -c "SELECT * FROM trades ORDER BY created_at DESC LIMIT 10;"
```

### Check PnL
```bash
psql $DATABASE_URL -c "SELECT SUM(pnl) as total_pnl FROM trades WHERE DATE(created_at) = CURRENT_DATE;"
```

### Restart All Services
```bash
railway restart
```

### Rollback Deployment
```bash
railway rollback
```
