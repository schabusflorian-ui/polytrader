# AlertManager Setup Guide

This guide explains how to configure AlertManager for Polytrader alerts.

## Quick Setup

### 1. Create Slack Webhook

1. Go to [Slack API Apps](https://api.slack.com/apps)
2. Click "Create New App" > "From scratch"
3. Name it "Polytrader Alerts" and select your workspace
4. Go to "Incoming Webhooks" in the sidebar
5. Toggle "Activate Incoming Webhooks" ON
6. Click "Add New Webhook to Workspace"
7. Select a channel (e.g., `#polytrader-alerts`)
8. Copy the webhook URL

### 2. Configure AlertManager

Edit `monitoring/alertmanager.yml` and replace all occurrences of:
```
https://hooks.slack.com/services/REPLACE_WITH_YOUR_WEBHOOK
```

With your actual webhook URL.

### 3. Create Alert Channels (Recommended)

Create these Slack channels for organized alerts:
- `#polytrader-critical` - Critical alerts requiring immediate action
- `#polytrader-alerts` - Warning and general alerts
- `#polytrader-info` - Informational alerts (optional)

### 4. Test Alerts

After starting the monitoring stack:

```bash
# Start monitoring
cd monitoring
docker-compose up -d

# Check AlertManager status
curl http://localhost:9093/-/healthy

# Send a test alert
curl -X POST http://localhost:9093/api/v1/alerts \
  -H "Content-Type: application/json" \
  -d '[{
    "labels": {
      "alertname": "TestAlert",
      "severity": "warning",
      "component": "test"
    },
    "annotations": {
      "summary": "This is a test alert",
      "description": "Testing AlertManager configuration"
    }
  }]'
```

## Alert Severity Levels

| Severity | Description | Notification |
|----------|-------------|--------------|
| `critical` | System down, trading stopped, data loss | Immediate, every 1h |
| `warning` | Degraded performance, potential issues | Standard, every 4h |
| `info` | Informational, no action needed | Daily digest |

## Alert Rules

Alert rules are defined in `monitoring/prometheus_alerts.yml`. Key alerts:

### Critical Alerts
- `PolytraderDown` - API server not responding
- `TradingLoopStuck` - Trading loop not processing
- `DatabaseConnectionPoolExhausted` - All DB connections in use
- `CircuitBreakerOpen` - External API circuit breaker tripped

### Warning Alerts
- `HighAPILatency` - API response time > 2s
- `HighSlippage` - Order slippage > 2%
- `LowOrderFillRate` - Fill rate < 80%
- `HighMemoryUsage` - Memory > 85%

## PagerDuty Integration (Optional)

For 24/7 on-call rotation:

1. Create a PagerDuty service
2. Add an "Events API v2" integration
3. Copy the routing key
4. Uncomment the PagerDuty section in `alertmanager.yml`:

```yaml
pagerduty_configs:
  - routing_key: 'YOUR_PAGERDUTY_ROUTING_KEY'
    severity: critical
```

## Silencing Alerts

To temporarily silence alerts (e.g., during maintenance):

```bash
# Via AlertManager UI
open http://localhost:9093

# Via API
curl -X POST http://localhost:9093/api/v2/silences \
  -H "Content-Type: application/json" \
  -d '{
    "matchers": [{"name": "alertname", "value": "HighAPILatency", "isRegex": false}],
    "startsAt": "2024-01-01T00:00:00Z",
    "endsAt": "2024-01-01T01:00:00Z",
    "createdBy": "admin",
    "comment": "Maintenance window"
  }'
```

## Troubleshooting

### Alerts not being sent
1. Check AlertManager logs: `docker logs alertmanager`
2. Verify webhook URL is correct
3. Check Slack channel permissions
4. Test with curl (see above)

### Too many alerts
1. Adjust `group_wait` and `group_interval` in `alertmanager.yml`
2. Add inhibition rules for related alerts
3. Increase `repeat_interval`

### Wrong channel
1. Check channel names in receiver configs
2. Ensure bot is added to channels
