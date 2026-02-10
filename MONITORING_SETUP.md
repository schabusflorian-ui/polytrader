# Production Monitoring Setup

**Date**: 2026-02-10
**Purpose**: Monitor Polytrader production system post-deployment
**Update Frequency**: Real-time (logs, metrics)

---

## Quick Start (First 30 Minutes)

### 1. Open Railway Dashboard
```
https://railway.app → Polytrader Project → Services → Polytrader
```

### 2. Watch Live Logs
```
Dashboard → Logs → Toggle "Live"
```

### 3. Check for Success Messages
```
Look for (should appear within 1 minute):
✅ "strategies_initialized"
✅ "alert_delivery_task_started"
✅ "reconciliation_task_started"
✅ "api_startup_complete"

Then should see every 30 seconds:
✅ "alerts_delivered" or "alert_delivery_loop_sleeping"

Then should see every 5 minutes:
✅ "reconciliation_check_complete"
```

### 4. Test API Health
```bash
curl https://polytrader-api.railway.app/health
# Should return: {"status":"ok",...}
```

---

## Real-Time Log Monitoring

### Critical Log Patterns

**Healthy System** (Expected):
```
[INFO] strategies_initialized
[INFO] alert_delivery_task_started
[INFO] reconciliation_task_started
[INFO] api_startup_complete
[INFO] alerts_delivered count=2
[INFO] reconciliation_check_complete matches=15 discrepancies=0
[INFO] correlation_monitor_updated
```

**Problems** (Investigate):
```
[ERROR] alert_delivery_failed error=...
[ERROR] reconciliation_failed error=...
[WARNING] circuit_breaker_open
[ERROR] database_connection_timeout
[CRITICAL] position_mismatch_detected
[CRITICAL] emergency_halt_triggered
```

### Log Filtering

**Watch Only Alerts**:
```bash
# In Railway logs, search for:
level:ERROR OR level:CRITICAL
```

**Watch Only Scheduled Tasks**:
```bash
level:INFO AND (alerts_delivered OR reconciliation_check)
```

**Watch Background Task Health**:
```bash
background_task OR alert_delivery OR reconciliation
```

---

## Key Metrics to Monitor

### 1. Alert Delivery Service

**Frequency**: Every 30 seconds

**Metric**: `alerts_delivered count=N`
```
Expected: Every 30 seconds in logs
Range: count=0 to count=10 (depending on alert volume)
Alert if: No message for 60+ seconds (task might be hung)
```

**Metric**: `alert_delivery_failed error=...`
```
Expected: Rare (< 1 per hour under normal conditions)
Alert if: More than 3 failures in 10 minutes
Action if: Check Slack webhook connectivity, check network
```

### 2. Position Reconciliation

**Frequency**: Every 5 minutes

**Metric**: `reconciliation_check_complete`
```
Expected: Every 5 minutes exactly
Fields to check:
- matches=N (should equal total active positions)
- discrepancies=0 (normal case)
Alert if: Any discrepancies > 0
```

**Metric**: `position_mismatch_detected`
```
Expected: 0 times per day (normal case)
Alert if: Appears even once
Action if: Immediately halt trading, investigate
```

### 3. API Health

**Metric**: HTTP response codes
```
200: Success (target > 99.9%)
4xx: Client error (target < 0.1%)
5xx: Server error (target < 0.05%)
Alert if: 5xx rate > 0.1%
```

**Metric**: Response latency
```
p50: target < 100ms
p95: target < 300ms
p99: target < 500ms
Alert if: p99 > 1000ms for sustained period
```

### 4. Connection Pool Health

**Metric**: `db_connection_pool_active`
```
Target: 5-15 active connections out of 100 max
Warning if: > 50 active connections
Critical if: > 90 active connections (near exhaustion)
```

**Metric**: `db_connection_wait_time`
```
Target: < 5ms average
Warning if: > 50ms
Critical if: > 100ms (indicates pool exhaustion)
```

### 5. Circuit Breaker Status

**Metric**: `circuit_breaker_open`
```
Expected: Should NOT appear in logs (closed is normal)
Alert if: Appears (indicates CLOB API issues)
Check: Network connectivity, API rate limits, service health
```

### 6. Background Task Health

**Metric**: Task startup messages (first deploy only)
```
alert_delivery_task_started
reconciliation_task_started
correlation_monitor_started
(Should appear once at startup)
```

**Metric**: Task cancellation on shutdown (expected)
```
cancelling_background_task task=alert_delivery
cancelling_background_task task=reconciliation
(Expected when service stops)
```

---

## Alert Rules

### 🔴 Critical Alerts (Page On-Call Immediately)

1. **Service Down** (no logs for 5 minutes)
   - Action: Check Railway status, restart service

2. **High Error Rate** (> 1% 5xx responses)
   - Action: Check logs for specific errors, consider rollback

3. **Position Mismatch Detected**
   - Action: Halt trading immediately, investigate database

4. **Emergency Halt Active**
   - Action: Investigate why positions couldn't close, check execution service

5. **Database Connection Pool Exhausted** (> 90 active)
   - Action: Check active queries, restart service if needed

### 🟡 Warning Alerts (Investigate Within 1 Hour)

1. **Alert Delivery Failures** (> 3 in 10 minutes)
   - Action: Check Slack webhook, network connectivity

2. **Reconciliation Failure** (any discrepancy detected)
   - Action: Investigate specific position differences

3. **Circuit Breaker Open** (CLOB API issues)
   - Action: Check API health, rate limits

4. **High API Response Time** (p99 > 500ms sustained)
   - Action: Check database performance, connection pool

5. **Elevated Error Rate** (0.5% - 1% responses are 5xx)
   - Action: Monitor trend, investigate if increasing

### 🟢 Info Alerts (For Awareness)

1. **Deployment Complete**
   - Info: All background tasks started successfully

2. **Daily Summary** (once per day)
   - Info: Metrics summary, alert count, uptime

---

## Slack Integration

### Set Up Slack Channel Notifications

**Create #polytrader-alerts channel**:
```
1. Slack: Create new channel → #polytrader-alerts
2. Invite: @trading-team, @devops, @risk-management
3. Set topic: "Polytrader production alerts and monitoring"
```

**Critical Alerts Go To**:
```
1. #polytrader-alerts (all team members)
2. @channel mention for true critical issues
3. Optional: PagerDuty for on-call rotation
```

**Alert Delivery Service Sends**:
```
- Position mismatch alerts
- Emergency halt notifications
- Any critical risk events
- System health checks (periodic)
```

**Message Format**:
```
🔴 CRITICAL: Position Mismatch Detected
Market: Polymarket ABC
Expected: 100 shares
Actual: 75 shares
Discrepancy: 25 shares
Time: 2026-02-10T21:30:15Z

Action: Halt trading and investigate
```

---

## Grafana Dashboard (Optional but Recommended)

### Create Dashboard

```
1. Go to Grafana: https://grafana.yourcompany.com
2. Create → Dashboard → Add Panel
```

### Panel 1: API Response Times
```
Title: API Response Times
Metric: api_request_duration_seconds
Visualize:
  - p50 (red line, target < 100ms)
  - p95 (yellow line, target < 300ms)
  - p99 (orange line, target < 500ms)
Alert: Trigger if p99 > 1000ms for 5 minutes
```

### Panel 2: Background Task Health
```
Title: Background Task Status
Metrics:
  - alert_delivery_last_run_seconds_ago (should be < 30s)
  - reconciliation_last_run_seconds_ago (should be < 300s)
Alert: Trigger if either > 2x normal
```

### Panel 3: Error Rate
```
Title: API Error Rate
Metric: rate(api_errors_total[5m])
Visualize: Line graph
Alert: Trigger if > 0.1%
```

### Panel 4: Connection Pool
```
Title: Database Connection Pool
Metrics:
  - db_connection_pool_active (current)
  - db_connection_pool_max (limit at 100)
Visualize: Gauge (warning at 50, critical at 90)
```

### Panel 5: Alerts Delivered
```
Title: Alerts Delivered Per Hour
Metric: rate(alerts_delivered_total[1h])
Visualize: Bar chart (one bar per hour)
Expected: Varies by usage, but should be > 0 per day
```

---

## Daily Monitoring Checklist

### Every Morning (After Deployment)

```
□ Check API status: curl https://polytrader-api.railway.app/health
□ Review overnight logs for any errors
□ Check alert delivery (should have run ~90 times if 24h = 2880 ÷ 30s)
□ Check reconciliation (should have run ~288 times if 24h = 1440 ÷ 5 min)
□ Verify no emergency halts triggered
□ Verify no circuit breaker trips
□ Check database connection pool health
□ Review any alerts from Slack
```

### Every Hour (During Active Trading)

```
□ Scan logs for ERROR or CRITICAL messages
□ Check API response times (should be < 200ms p50)
□ Verify background tasks still running (check for task messages)
□ Check error rate (should be < 0.1%)
□ Monitor Slack for any alerts
```

### End of Day

```
□ Summarize day's alerts and issues
□ Check daily statistics:
  - Total requests processed
  - Error count and rate
  - Alerts delivered
  - Reconciliation checks completed
  - Any mismatches detected
□ Document any issues found
□ Plan for next day
```

---

## Troubleshooting Guide

### Problem: No Background Task Logs

**Symptoms**:
- No "alert_delivery_task_started" message
- No "alerts_delivered" messages

**Causes**:
1. Task failed to start (check startup errors)
2. Task is stuck/hung
3. Service restarted

**Fix**:
```bash
# Check logs for "alert_delivery_task_started"
# If not present, check for exceptions during startup
# If present but no activity, task might be hung
# Restart service: Railway Dashboard → Restart
```

### Problem: Alert Delivery Not Working

**Symptoms**:
- No Slack messages in #polytrader-alerts
- Logs show "alerts_delivered count=0" or missing

**Causes**:
1. Slack webhook URL incorrect
2. Webhook endpoint unreachable
3. Alert service not running

**Fix**:
```bash
# 1. Verify Slack webhook is configured
# 2. Check firewall/network access to Slack
# 3. Restart alert delivery service:
#    Railway Dashboard → Restart or Comment out and redeploy
```

### Problem: Reconciliation Mismatch Detected

**Symptoms**:
- Log message: "position_mismatch_detected"
- Specific position has different quantity than broker

**Causes**:
1. Partial fill not yet synchronized
2. Order execution issue
3. Database sync lag

**Fix**:
```bash
# 1. Check Slack alert for specific position details
# 2. Compare database vs broker positions manually
# 3. If broker is correct: Manual database update needed
# 4. If broker is wrong: Contact broker support
# 5. Halt trading until resolved (use emergency_halt)
```

### Problem: Connection Pool Exhaustion

**Symptoms**:
- Logs: "db_connection_pool_exhausted" or similar
- API requests timing out
- Slow responses

**Causes**:
1. Too many concurrent requests
2. Connections not being returned
3. Database load too high

**Fix**:
```bash
# 1. Reduce traffic if possible
# 2. Check for long-running queries:
#    SELECT * FROM pg_stat_activity WHERE state = 'active'
# 3. Kill long-running queries if needed
# 4. Increase pool size if need more capacity
# 5. Restart service to reset connections
```

### Problem: Circuit Breaker Open

**Symptoms**:
- Logs: "circuit_breaker_open clob_api"
- Trading orders failing

**Causes**:
1. CLOB API unreachable
2. Rate limits exceeded
3. API returning errors

**Fix**:
```bash
# 1. Check CLOB API status: https://status.polymarket.com
# 2. Verify network connectivity
# 3. Check rate limit status
# 4. Wait 30-60 seconds for circuit breaker to reset
# 5. If persistent, contact Polymarket support
```

---

## Performance Baselines

After first 24 hours of successful operation, establish baselines:

```
API Response Times:
- p50: _____ ms (typical: 50-100ms)
- p95: _____ ms (typical: 150-300ms)
- p99: _____ ms (typical: 300-500ms)

Error Rate:
- Daily average: _____ % (typical: < 0.05%)
- Max spike: _____ % (typical: < 0.5%)

Background Tasks:
- Alert delivery: _____ times/hour (typical: 2)
- Reconciliation: _____ times/day (typical: 288)
- Mismatches detected: _____ (typical: 0)

Database:
- Avg active connections: _____ (typical: 3-5)
- Max observed: _____ (typical: < 20)
- Pool exhaustion events: _____ (typical: 0)
```

---

## Escalation Procedures

### Level 1: Automated Alert (0-5 minutes)
- Slack notification sent
- Monitored system checks if transient
- Auto-recovery if possible

### Level 2: Team Notification (5-15 minutes)
- If issue persists, @channel in Slack
- On-call engineer joins investigation
- Begin manual diagnostics

### Level 3: Management Notification (15+ minutes)
- If still unresolved, notify management
- Determine if trading should be halted
- Prepare rollback if needed

### Level 4: Incident Response (Critical Only)
- Full team mobilization
- Trading halt decision
- Formal incident investigation
- Post-mortem planning

---

## Success Criteria (24-Hour Mark)

✅ **Deployment Successful if**:

1. **Uptime**: > 99.9% (< 9 seconds downtime)
2. **Error Rate**: < 0.1% (< 1 in 1000 requests)
3. **Background Tasks**: All running as expected
4. **Alerts Delivered**: > 0 (proof system is monitoring)
5. **Reconciliation**: 0 mismatches detected
6. **Circuit Breaker**: Never opened
7. **Connection Pool**: Never exhausted
8. **No Critical Incidents**: Zero critical issues

If all criteria met → System is production ready for live trading

---

**End of Monitoring Setup**
