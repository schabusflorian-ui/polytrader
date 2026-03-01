# Pre-Go-Live Checklist

**Purpose:** Verify system readiness before deploying live trading

**Last Updated:** 2026-02-08
**Status:** Phase 4.4 - Live Trading Preparation

---

## Overview

This checklist must be completed and reviewed before enabling live trading. Each section contains critical items that must be verified to ensure safe, compliant, and reliable operation.

**Approval Required:**
- [ ] Technical Lead review
- [ ] Operations review
- [ ] Final sign-off

---

## 1. Configuration Review

### Environment Variables

- [ ] **POLYMARKET_API_KEY** set in Railway secrets
- [ ] **DATABASE_URL** set and verified (connection tested)
- [ ] **ENVIRONMENT** set to `production` (not `development` or `staging`)
- [ ] **LOG_LEVEL** set to `info` or `warning` (not `debug`)
- [ ] **SENTRY_DSN** set for error tracking (if using Sentry)
- [ ] **PAGERDUTY_API_KEY** set for critical alerts (if using PagerDuty)
- [ ] **SLACK_WEBHOOK_URL** set for operational alerts (if using Slack)

**Verification:**
```bash
# On Railway, check environment variables
railway vars
```

### Safety Limits

#### Position Limits
- [ ] **Max position per market:** $50-$100 (conservative for initial deployment)
- [ ] **Max total exposure:** $5,000-$10,000 (start small)
- [ ] **Max category concentration:** 30% of portfolio
- [ ] **Max single position:** 10% of portfolio

#### Drawdown Limits
- [ ] **Max daily drawdown:** 3-5% (very strict initially)
- [ ] **Max weekly drawdown:** 8-10%
- [ ] **Max drawdown from peak:** 15-20%
- [ ] **Circuit breaker cooldown:** 60 minutes minimum

#### Order Rate Limits
- [ ] **Max orders per minute:** 5-10 (prevent runaway)
- [ ] **Max orders per hour:** 50-100
- [ ] **Max order size:** $200-$500 per order
- [ ] **Rate limit cooldown:** 5 minutes

**Verification:**
```python
from polytrader.safety import SafetyConfig

config = SafetyConfig.production()
print(config)  # Review all limits
```

### Trading Parameters

- [ ] **Kelly fraction:** 0.25 (quarter Kelly for safety)
- [ ] **Minimum liquidity:** $1,000-$2,000 per market
- [ ] **Minimum 24h volume:** $500 per market
- [ ] **Time-to-close constraint:** 6 hours minimum before close
- [ ] **Max spread:** 3-5% (reject wide spreads)
- [ ] **Probability range:** 5%-95% (avoid extremes)

**Verification:**
```python
from polytrader.safety import SafetyConfig

config = SafetyConfig.production()
assert config.min_liquidity >= 1000
assert config.min_time_to_close_hours >= 6
```

---

## 2. Secrets Management

### API Keys

- [ ] **Polymarket API key** stored in Railway secrets (NOT in code)
- [ ] **Database credentials** stored in Railway secrets
- [ ] **Third-party API keys** (if any) stored in Railway secrets
- [ ] **No secrets in Git history** (run `git log -p | grep -i "api_key"` to verify)
- [ ] **No secrets in code** (run `rg -i "api_key|password|secret" src/` to verify)

**Verification:**
```bash
# Check for secrets in code
rg -i "api_key|password|secret|token" src/ --type py

# Should return only imports/variable names, not actual values
```

### Key Rotation

- [ ] **Key rotation procedure documented** (see below)
- [ ] **Test key rotation** in staging environment
- [ ] **Emergency key revocation plan** in place
- [ ] **Backup access method** if primary API key fails

**Key Rotation Procedure:**
1. Generate new API key in Polymarket dashboard
2. Add new key to Railway secrets as `POLYMARKET_API_KEY_NEW`
3. Update code to try new key, fallback to old key
4. Deploy and verify new key works
5. Remove old key from Railway secrets
6. Deploy again with only new key

---

## 3. Monitoring & Alerts

### Critical Alerts (PagerDuty / Immediate Response)

- [ ] **Kill switch activation** → PagerDuty page
- [ ] **Circuit breaker trip** → PagerDuty page
- [ ] **Drawdown > 10%** → PagerDuty page + Slack
- [ ] **API failures > 5 consecutive** → PagerDuty page
- [ ] **Position sync error** → PagerDuty page (data integrity issue)
- [ ] **Database connection lost** → PagerDuty page

**Test Procedure:**
```python
# Trigger test alert
from polytrader.monitoring import AlertManager

alert_mgr = AlertManager()
alert_mgr.send_test_alert("pagerduty", "Test from pre-go-live checklist")
```

### Operational Alerts (Slack / Email / Non-Critical)

- [ ] **Daily PnL summary** → Slack (end of day)
- [ ] **Low balance warning** (<$1,000) → Email
- [ ] **Data staleness** (>10 min old) → Slack
- [ ] **No trades in 24h** → Email (may indicate stuck loop)
- [ ] **Strategy IC drop** (<0.05) → Email (strategy degrading)
- [ ] **High slippage** (>50bps avg) → Slack (execution quality issue)

**Test Procedure:**
```bash
# Send test Slack alert
curl -X POST "$SLACK_WEBHOOK_URL" \
  -H 'Content-Type: application/json' \
  -d '{"text":"Test alert from pre-go-live checklist"}'
```

### Monitoring Dashboards

- [ ] **Grafana/Datadog dashboard** accessible
- [ ] **Railway metrics** accessible
- [ ] **Database monitoring** enabled (query performance, connection pool)
- [ ] **Log aggregation** working (Logtail, Papertrail, or Datadog)

---

## 4. Operational Procedures

### Incident Response Playbook

- [ ] **Kill Switch Activation:** Documented procedure (see `INCIDENT_RESPONSE_PLAYBOOK.md`)
- [ ] **Circuit Breaker Override:** Manual reset procedure documented
- [ ] **Position Reconciliation:** Procedure for fixing position sync errors
- [ ] **API Outage Response:** Fallback procedures if Polymarket API fails
- [ ] **Database Outage Response:** Procedure for database connection loss

**Verification:**
- [ ] Incident response playbook reviewed by team
- [ ] Contact information up to date (on-call, escalation)

### Runbooks

- [ ] **Starting/Stopping Services:** Runbook exists (see `OPERATIONAL_RUNBOOKS.md`)
- [ ] **Deploying Updates:** Runbook exists
- [ ] **Rolling Back Deployments:** Runbook exists
- [ ] **Database Migrations:** Runbook exists
- [ ] **Manual Kill Switch Activation:** Runbook exists
- [ ] **Manual Position Adjustment:** Runbook exists

**Verification:**
- [ ] All runbooks reviewed and validated
- [ ] Test runbooks in staging environment

### On-Call Rotation

- [ ] **On-call responsibilities defined** (who monitors, who responds)
- [ ] **Escalation path documented** (primary → secondary → technical lead)
- [ ] **Paging system tested** (PagerDuty or equivalent)
- [ ] **Response time SLA defined** (e.g., respond within 15 minutes)

---

## 5. Testing Validation

### Unit & Integration Tests

- [ ] **All unit tests passing** (`pytest tests/unit/`)
- [ ] **All integration tests passing** (`pytest tests/integration/`)
- [ ] **Safety tests passing** (69 tests in `tests/unit/safety/`, `tests/integration/safety/`)
- [ ] **Edge case tests passing** (if created)
- [ ] **Test coverage** ≥ 80% for safety-critical modules

**Verification:**
```bash
# Run all tests
pytest tests/ -v --cov=src/polytrader/safety --cov-report=term-missing

# Should see 69 safety tests pass, 0 failures
```

### Paper Trading Validation

- [ ] **7+ days of paper trading completed** (no real money)
- [ ] **Paper trading logs reviewed** (no unexpected behavior)
- [ ] **PnL calculations verified** (match manual calculations)
- [ ] **Position sync verified** (positions match Polymarket API)
- [ ] **No safety violations** during paper trading (or violations were intentional tests)

**Verification:**
```bash
# Check paper trading logs
railway logs --service paper-trading | grep -E "order_submitted|trade_executed|safety_violation"

# Review last 7 days of trades
psql $DATABASE_URL -c "SELECT COUNT(*), SUM(pnl) FROM trades WHERE created_at > NOW() - INTERVAL '7 days';"
```

### Safety Controls Validation

- [ ] **Kill switch tested:** Halts trading immediately when activated
- [ ] **Position limits tested:** Rejects orders exceeding per-market limit
- [ ] **Total exposure limit tested:** Rejects orders exceeding total exposure
- [ ] **Circuit breaker tested:** Trips at configured drawdown threshold
- [ ] **Rate limiter tested:** Blocks orders when per-minute limit exceeded
- [ ] **Compliance checks tested:** Rejects ineligible markets (closed, low liquidity, etc.)

**Verification:**
```bash
# Run safety integration tests
pytest tests/integration/safety/test_pre_trade_flow.py -v

# Should see all 10 integration tests pass
```

---

## 6. Compliance & Legal

### Terms of Service

- [ ] **Polymarket Terms of Service** reviewed and accepted
- [ ] **Trading restrictions** understood (no wash trading, manipulation, etc.)
- [ ] **Geographic restrictions** complied with (Polymarket may be restricted in some jurisdictions)
- [ ] **Automated trading policy** reviewed (Polymarket allows bots, but verify current ToS)

### Risk Disclosures

- [ ] **Risk of total capital loss** understood and accepted
- [ ] **No guarantee of profits** acknowledged
- [ ] **Software may have bugs** acknowledged
- [ ] **Market risk** understood (prediction markets can be volatile)
- [ ] **Counterparty risk** understood (Polymarket smart contract risk)

### Capital Allocation

- [ ] **Only risk capital allocated** (can afford to lose 100% without lifestyle impact)
- [ ] **Position sizes appropriate for account** (max single position < 10% of portfolio)
- [ ] **Diversification across markets** (not all capital in one market/category)
- [ ] **Initial capital conservative** ($5,000-$10,000 for first deployment)
- [ ] **Withdrawal plan** documented (when to take profits, when to stop)

---

## 7. Deployment Readiness

### Code Quality

- [ ] **All tests passing** (unit, integration, safety)
- [ ] **No critical TODO comments** in production code
- [ ] **Code reviewed** (peer review or self-review with checklist)
- [ ] **Documentation up to date** (README, API docs, runbooks)
- [ ] **Type hints complete** (all functions have type hints)
- [ ] **No print statements** in production code (use logging instead)

**Verification:**
```bash
# Check for TODO comments
rg -i "TODO|FIXME|HACK|XXX" src/ --type py

# Check for print statements
rg "print\(" src/ --type py

# Run linters
ruff check src/
mypy src/polytrader/safety/
```

### Infrastructure

- [ ] **Railway services healthy** (all 6 services running)
- [ ] **Database backups enabled** (automated daily backups)
- [ ] **Database connection pool configured** (prevent connection exhaustion)
- [ ] **Monitoring dashboards accessible** (Grafana, Datadog, or Railway metrics)
- [ ] **Logs aggregated and searchable** (Logtail, Papertrail, or Datadog)
- [ ] **Disk space sufficient** (Railway plan has enough storage)
- [ ] **Memory limits appropriate** (services don't OOM)

**Verification:**
```bash
# Check Railway services
railway status

# Check database connection
psql $DATABASE_URL -c "SELECT version();"

# Check disk space
railway run bash -c "df -h"
```

### Rollback Plan

- [ ] **Previous stable version identified** (Git commit hash or tag)
- [ ] **Rollback procedure documented** (see `OPERATIONAL_RUNBOOKS.md#Rollback`)
- [ ] **Database migrations reversible** (down migrations exist)
- [ ] **Downtime estimate documented** (how long will rollback take?)
- [ ] **Rollback tested in staging** (verify rollback procedure works)

**Rollback Procedure:**
1. Stop trading loop: `railway run --service paper-trading -- kill -TERM 1`
2. Revert deployment: `railway rollback`
3. Run down migrations: `railway run -- alembic downgrade -1`
4. Restart services: `railway up`

---

## Final Sign-Off

### Pre-Deployment Review

- [ ] **All checklist items completed** and verified
- [ ] **Critical items verified** (safety, secrets, monitoring)
- [ ] **Team briefed** on deployment plan and rollback procedure
- [ ] **On-call person identified** and notified

### Deployment Authorization

- [ ] **Technical Lead approval:** __________________________ Date: __________
- [ ] **Operations approval:** __________________________ Date: __________
- [ ] **Final sign-off:** __________________________ Date: __________

### Post-Deployment Monitoring

After deployment, monitor for:
- [ ] **First 1 hour:** Watch logs continuously, verify no errors
- [ ] **First 24 hours:** Check trades every 2-4 hours, verify safety controls working
- [ ] **First week:** Daily PnL review, check for unexpected behavior

---

## Emergency Procedures

### If Something Goes Wrong

1. **Activate Kill Switch Immediately:**
   ```bash
   railway run --service paper-trading -- python -c "from polytrader.safety import get_safety_controls; get_safety_controls().activate_kill_switch('Emergency stop', 'operator')"
   ```

2. **Stop All Services:**
   ```bash
   railway down
   ```

3. **Notify Team:** Use pre-defined escalation path

4. **Investigate:** Review logs, check positions, verify PnL

5. **Rollback if Necessary:** Follow rollback procedure

---

## Notes

- This checklist should be reviewed and updated after each deployment
- Add items specific to your organization's requirements
- Keep checklist in version control (this file)
- Archive completed checklists for audit trail
