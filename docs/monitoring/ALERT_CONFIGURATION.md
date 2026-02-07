# Alert Configuration

## Overview

This document describes the alerting strategy for autonomous trading agents, including severity levels, channels, and escalation procedures.

## Alert Channels

### PagerDuty (Critical Only)

**Use For:**
- Circuit breaker trips
- Deployment failures
- Retirement recommendations
- System-wide failures

**Integration:**
```python
# In src/polytrader/monitoring/alerting.py
import requests
import os

def send_pagerduty_alert(severity, title, details):
    """Send alert to PagerDuty."""
    payload = {
        "routing_key": os.getenv("PAGERDUTY_ROUTING_KEY"),
        "event_action": "trigger",
        "dedup_key": f"{details.get('agent_name', 'system')}_{details.get('alert_type')}",
        "payload": {
            "summary": title,
            "severity": severity,  # "critical", "error", "warning", "info"
            "source": "polytrader",
            "custom_details": details,
        },
    }

    response = requests.post(
        "https://events.pagerduty.com/v2/enqueue",
        json=payload,
    )
    return response.status_code == 202
```

### Slack (Warnings and Info)

**Channels:**
- `#trading-alerts` - All trading alerts
- `#agent-performance` - Performance updates
- `#deployments` - Deployment notifications

**Integration:**
```python
def send_slack_alert(channel, severity, message, details):
    """Send alert to Slack."""
    webhook_url = os.getenv("SLACK_WEBHOOK_URL")

    severity_emoji = {
        "critical": "🚨",
        "warning": "⚠️",
        "info": "ℹ️",
        "success": "✅",
    }

    color_map = {
        "critical": "danger",
        "warning": "warning",
        "info": "#439FE0",
        "success": "good",
    }

    payload = {
        "channel": channel,
        "username": "Polytrader Agent Monitor",
        "icon_emoji": severity_emoji.get(severity, "🤖"),
        "text": f"{severity_emoji.get(severity, '')} {message}",
        "attachments": [
            {
                "color": color_map.get(severity, "#439FE0"),
                "fields": [
                    {"title": key, "value": str(value), "short": True}
                    for key, value in details.items()
                ],
                "footer": "Polytrader",
                "ts": int(time.time()),
            }
        ],
    }

    response = requests.post(webhook_url, json=payload)
    return response.status_code == 200
```

### Email (Daily Summaries)

**Recipients:**
- Team lead
- Compliance officer
- Operations team

**Content:**
- Daily performance summary
- Agent promotions/retirements
- Capital allocation changes
- System health metrics

## Alert Rules

### Agent Performance Alerts

#### 1. Circuit Breaker Tripped

**Severity:** CRITICAL (PagerDuty)
**Trigger:** Circuit breaker state changes to OPEN
**Response Time:** < 5 minutes

**Alert Template:**
```
🚨 CIRCUIT BREAKER TRIPPED

Agent: {agent_name}
Trigger: {trigger_type}
Value: {trigger_value} (threshold: {threshold_value})
Consecutive Losses: {consecutive_losses}
Loss Amount: ${loss_amount}

Action Required: Investigate immediately
Runbook: docs/runbooks/03_CIRCUIT_BREAKER_RESPONSE.md
```

**Grafana Alert Rule:**
```yaml
name: Circuit Breaker Tripped
condition:
  - query:
      sql: |
        SELECT COUNT(*)
        FROM agent_deployment_state
        WHERE metadata->'__circuit_breaker__'->>'state' = 'open'
          AND updated_at > NOW() - INTERVAL '5 minutes'
    threshold:
      value: 0
      operator: gt
notification:
  - pagerduty
  - slack: #trading-alerts
```

#### 2. Retirement Risk

**Severity:** WARNING (Slack)
**Trigger:** Agent meets retirement criteria
**Response Time:** < 1 hour

**Alert Template:**
```
⚠️ AGENT AT RETIREMENT RISK

Agent: {agent_name}
Stage: {lifecycle_stage}
Warnings:
  - {warning_1}
  - {warning_2}

Current Performance:
  30-day Sharpe: {sharpe_30d}
  Max Drawdown: {drawdown}%
  Consecutive Losses: {consecutive_losses}

Action: Review and decide on retirement
```

**Grafana Alert Rule:**
```yaml
name: Retirement Risk
condition:
  - query:
      sql: |
        SELECT
          agent_name,
          sharpe_ratio_30d,
          max_drawdown_30d,
          consecutive_losses
        FROM live_performance_snapshots
        WHERE snapshot_time = (SELECT MAX(snapshot_time) FROM live_performance_snapshots)
          AND (
            sharpe_ratio_30d < 0.3 OR
            max_drawdown_30d > 20 OR
            consecutive_losses >= 10
          )
notification:
  - slack: #trading-alerts
```

#### 3. Live vs Backtest Divergence

**Severity:** WARNING (Slack)
**Trigger:** Divergence > 50%
**Response Time:** < 2 hours

**Alert Template:**
```
⚠️ PERFORMANCE DIVERGENCE DETECTED

Agent: {agent_name}
Live Sharpe: {live_sharpe}
Backtest Sharpe: {backtest_sharpe}
Divergence: {divergence_pct}%

Recommended Action: Review strategy and consider rollback
Runbook: docs/runbooks/02_ROLLBACK_DEPLOYMENT.md
```

#### 4. Low Trade Volume

**Severity:** INFO (Slack)
**Trigger:** < 5 trades in 24 hours for active agent
**Response Time:** Next business day

**Alert Template:**
```
ℹ️ LOW TRADE VOLUME

Agent: {agent_name}
Trades (24h): {trade_count}
Expected: > 5

Possible Causes:
  - Markets not meeting entry criteria
  - Signal strength below threshold
  - Circuit breaker in half-open state
  - Orderbook quality issues
```

### Deployment Alerts

#### 5. Deployment Approved

**Severity:** INFO (Slack)
**Channel:** #deployments

**Alert Template:**
```
✅ DEPLOYMENT APPROVED

Agent: {agent_name}
Stage: {deployment_mode}
Capital: ${allocated_capital}
Tournament Rank: {tournament_rank}
Approval: Automated (passed safety gates)

Monitoring: Canary period started (24 hours)
```

#### 6. Deployment Failed

**Severity:** WARNING (Slack + PagerDuty if critical)
**Response Time:** < 1 hour

**Alert Template:**
```
❌ DEPLOYMENT FAILED

Agent: {agent_name}
Failure Reason: {failure_reason}
Safety Gate Failed: {gate_failed}

Metrics:
  Sharpe: {sharpe}
  Trades: {trades}
  Overfitting Score: {overfitting_score}

Action: Review safety gates or improve strategy
```

#### 7. Canary Halted

**Severity:** WARNING (Slack)
**Response Time:** < 30 minutes

**Alert Template:**
```
🛑 CANARY DEPLOYMENT HALTED

Agent: {agent_name}
Halt Reason: {halt_reason}
Time in Canary: {duration_hours} hours

Performance:
  Live Sharpe: {live_sharpe}
  Backtest Sharpe: {backtest_sharpe}
  Divergence: {divergence_pct}%

Action: Investigate and decide on rollback
Runbook: docs/runbooks/02_ROLLBACK_DEPLOYMENT.md
```

### System Health Alerts

#### 8. Database Connection Issues

**Severity:** CRITICAL (PagerDuty)
**Trigger:** Connection pool exhausted or query failures > 10%

**Alert Template:**
```
🚨 DATABASE CONNECTION ISSUES

Active Connections: {active_connections} / {max_connections}
Failed Queries (5m): {failed_queries}
Slow Queries (>1s): {slow_queries}

Impact: Trading may be affected
Action: Check database health immediately
```

#### 9. API Rate Limit Approaching

**Severity:** WARNING (Slack)
**Trigger:** > 80% of rate limit consumed

**Alert Template:**
```
⚠️ API RATE LIMIT APPROACHING

Endpoint: {endpoint}
Current Rate: {current_rate} requests/minute
Limit: {rate_limit} requests/minute
Usage: {usage_pct}%

Action: Reduce request frequency or increase limit
```

#### 10. Data Staleness

**Severity:** WARNING (Slack)
**Trigger:** No orderbook updates for > 5 minutes

**Alert Template:**
```
⚠️ STALE DATA DETECTED

Market: {market_id}
Last Update: {last_update} ({staleness_minutes} minutes ago)
Expected Frequency: < 1 minute

Impact: Trading may use outdated prices
Action: Check data collection pipeline
```

### Capital Alerts

#### 11. Capital Utilization High

**Severity:** INFO (Slack)
**Trigger:** > 90% of total capital allocated

**Alert Template:**
```
ℹ️ HIGH CAPITAL UTILIZATION

Total Capital: ${total_capital}
Allocated: ${allocated_capital} ({utilization_pct}%)
Available: ${available_capital}

Action: Consider freeing capital from underperforming agents
```

#### 12. Capital Freed (Agent Retired)

**Severity:** INFO (Slack)
**Channel:** #agent-performance

**Alert Template:**
```
ℹ️ CAPITAL FREED

Agent: {agent_name}
Stage: RETIRED
Reason: {retirement_reason}
Capital Freed: ${freed_capital}

Available for Allocation: ${total_available}
```

## Alert Aggregation

Prevent alert fatigue with aggregation rules:

### 1. Multiple Circuit Breakers (System-Wide Issue)

If ≥ 3 circuit breakers trip within 5 minutes:
- Send single CRITICAL alert instead of individual alerts
- Escalate to "system-wide trading halt" procedure
- Implies market event or infrastructure failure

### 2. Retirement Risk (Same Agent)

If same agent triggers multiple retirement warnings:
- Aggregate into single alert per 4 hours
- Include cumulative warning count

### 3. Data Staleness (Multiple Markets)

If > 10 markets have stale data:
- Send single "data pipeline failure" alert
- List affected markets
- Escalate to infrastructure team

## Alert Schedules

### Immediate (24/7)

- Circuit breaker trips
- Deployment failures
- System-wide failures
- Database issues

### Business Hours Only (9 AM - 6 PM)

- Low trade volume
- High capital utilization
- Non-critical performance warnings

### Daily Summary (8 AM)

Email summary including:
- Agent performance summary
- Deployments/retirements in last 24h
- Capital allocation changes
- System health metrics

### Weekly Report (Monday 9 AM)

Detailed weekly report including:
- Tournament results
- Top/bottom performers
- Capital efficiency metrics
- System uptime and reliability

## Escalation Procedures

### Level 1: On-Call Engineer (5 minutes)

Handle:
- Circuit breaker trips
- Deployment issues
- Minor system issues

### Level 2: Team Lead (15 minutes)

Escalate if:
- Multiple circuit breakers tripped
- System-wide trading halt needed
- Critical deployment decision required
- Data integrity concerns

### Level 3: VP Engineering (30 minutes)

Escalate if:
- Financial losses > $10,000
- Regulatory concerns
- Major system outage
- Security incident

## Testing Alerts

```bash
# Test PagerDuty integration
python3 scripts/monitoring/test_pagerduty_alert.py

# Test Slack integration
python3 scripts/monitoring/test_slack_alert.py

# Test end-to-end alert flow
python3 scripts/monitoring/test_alert_pipeline.py \
  --agent-name test_agent \
  --alert-type circuit_breaker \
  --dry-run
```

## Monitoring the Monitors

### Alert Delivery Monitoring

Track alert delivery success rate:

```sql
CREATE TABLE alert_delivery_log (
  id SERIAL PRIMARY KEY,
  alert_type VARCHAR(100),
  severity VARCHAR(50),
  channel VARCHAR(50),
  delivered_successfully BOOLEAN,
  delivery_time_ms INTEGER,
  error_message TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Alert delivery success rate (last 24h)
SELECT
  channel,
  COUNT(*) as total_alerts,
  SUM(CASE WHEN delivered_successfully THEN 1 ELSE 0 END) as successful,
  ROUND(AVG(delivery_time_ms), 0) as avg_delivery_ms
FROM alert_delivery_log
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY channel;
```

### Alert Response Tracking

Track how quickly alerts are acknowledged:

```sql
CREATE TABLE alert_acknowledgments (
  id SERIAL PRIMARY KEY,
  alert_id VARCHAR(255),
  acknowledged_by VARCHAR(100),
  acknowledged_at TIMESTAMPTZ,
  alert_sent_at TIMESTAMPTZ,
  response_time_seconds INTEGER,
  resolution_notes TEXT
);
```

## Environment Variables

Required environment variables:

```bash
# PagerDuty
export PAGERDUTY_ROUTING_KEY="your_routing_key"

# Slack
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
export SLACK_TRADING_ALERTS_CHANNEL="#trading-alerts"
export SLACK_AGENT_PERFORMANCE_CHANNEL="#agent-performance"
export SLACK_DEPLOYMENTS_CHANNEL="#deployments"

# Email
export SMTP_HOST="smtp.gmail.com"
export SMTP_PORT="587"
export SMTP_USERNAME="alerts@yourcompany.com"
export SMTP_PASSWORD="your_password"
export ALERT_EMAIL_RECIPIENTS="team-lead@yourcompany.com,ops@yourcompany.com"
```

## Related Documentation

- [Grafana Dashboards](./GRAFANA_DASHBOARDS.md)
- [Runbooks](../runbooks/)
- [Performance Monitoring](../../scripts/monitoring/agent_performance_monitor.py)
