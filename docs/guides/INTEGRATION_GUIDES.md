# Integration Guides - Slack, PagerDuty, Email

Complete step-by-step guides for integrating Polytrader alerts with your notification platforms.

---

## Table of Contents

1. [Slack Integration](#slack-integration)
2. [PagerDuty Integration](#pagerduty-integration)
3. [Email Integration](#email-integration)
4. [Microsoft Teams Integration](#microsoft-teams-integration)
5. [Discord Integration](#discord-integration)
6. [Custom Webhook Integration](#custom-webhook-integration)

---

## Slack Integration

### Step 1: Create Slack App

1. Go to https://api.slack.com/apps
2. Click "Create New App"
3. Choose "From scratch"
4. Name it "Polytrader Alerts"
5. Select your workspace

### Step 2: Enable Incoming Webhooks

1. In your app settings, click "Incoming Webhooks"
2. Toggle "Activate Incoming Webhooks" to **On**
3. Click "Add New Webhook to Workspace"
4. Select the channel (e.g., `#polytrader-alerts`)
5. Click "Allow"
6. Copy the webhook URL (starts with `https://hooks.slack.com/services/...`)

### Step 3: Configure AlertManager

Edit `monitoring/alertmanager.yml`:

```yaml
global:
  slack_api_url: 'https://hooks.slack.com/services/YOUR/WEBHOOK/URL'

receivers:
  - name: 'slack-critical'
    slack_configs:
      - channel: '#polytrader-critical'
        title: '🚨 CRITICAL: {{ .GroupLabels.alertname }}'
        text: |
          {{ range .Alerts }}
          **Alert:** {{ .Labels.alertname }}
          **Severity:** {{ .Labels.severity }}
          **Component:** {{ .Labels.component }}
          **Summary:** {{ .Annotations.summary }}
          **Description:** {{ .Annotations.description }}
          **Action:** {{ .Annotations.action }}
          **Instance:** {{ .Labels.instance }}
          {{ end }}
        send_resolved: true
        color: '{{ if eq .Status "firing" }}danger{{ else }}good{{ end }}'
  
  - name: 'slack-warning'
    slack_configs:
      - channel: '#polytrader-alerts'
        title: '⚠️ WARNING: {{ .GroupLabels.alertname }}'
        text: |
          {{ range .Alerts }}
          **Alert:** {{ .Labels.alertname }}
          **Summary:** {{ .Annotations.summary }}
          **Action:** {{ .Annotations.action }}
          {{ end }}
        send_resolved: true
        color: 'warning'
```

### Step 4: Configure Routing

```yaml
route:
  routes:
    - match:
        severity: critical
      receiver: 'slack-critical'
    
    - match:
        severity: warning
      receiver: 'slack-warning'
```

### Step 5: Restart AlertManager

```bash
cd monitoring
docker-compose restart alertmanager
```

### Step 6: Test Integration

```bash
# Send test alert
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {
      "alertname": "TestAlert",
      "severity": "warning",
      "component": "test"
    },
    "annotations": {
      "summary": "This is a test alert from Polytrader",
      "action": "No action needed - this is a test"
    }
  }
]'
```

Check your Slack channel - you should see the alert!

### Customizing Slack Messages

**Add emoji based on severity:**

```yaml
slack_configs:
  - title: '{{ if eq .Labels.severity "critical" }}🚨{{ else if eq .Labels.severity "warning" }}⚠️{{ else }}ℹ️{{ end }} {{ .GroupLabels.alertname }}'
```

**Add quick action buttons:**

```yaml
slack_configs:
  - actions:
      - type: button
        text: 'View Grafana'
        url: 'http://localhost:3000'
      - type: button
        text: 'View Logs'
        url: 'http://localhost:8000/logs'
```

**Mention users for critical alerts:**

```yaml
slack_configs:
  - text: |
      <!here> Critical alert fired!
      {{ range .Alerts }}{{ .Annotations.summary }}{{ end }}
```

---

## PagerDuty Integration

### Step 1: Create PagerDuty Service

1. Log in to PagerDuty
2. Go to **Configuration** → **Services**
3. Click **+ New Service**
4. Name: "Polytrader Production"
5. Escalation Policy: Select your on-call policy
6. Integrations: Choose "Use our API directly"
7. Click **Create Service**
8. Copy the **Integration Key**

### Step 2: Configure AlertManager

Edit `monitoring/alertmanager.yml`:

```yaml
receivers:
  - name: 'pagerduty-critical'
    pagerduty_configs:
      - service_key: 'YOUR_INTEGRATION_KEY_HERE'
        description: '{{ .GroupLabels.alertname }} - {{ .GroupLabels.severity }}'
        details:
          firing: '{{ range .Alerts }}{{ .Annotations.summary }}{{ end }}'
          num_firing: '{{ .Alerts.Firing | len }}'
          severity: '{{ .GroupLabels.severity }}'
          component: '{{ .GroupLabels.component }}'
        client: 'Polytrader AlertManager'
        client_url: 'http://localhost:9093'
```

### Step 3: Route Critical Alerts to PagerDuty

```yaml
route:
  routes:
    - match:
        severity: critical
      receiver: 'pagerduty-critical'
      continue: true  # Also send to Slack
```

### Step 4: Restart AlertManager

```bash
docker-compose restart alertmanager
```

### Step 5: Test Integration

```bash
# Send test critical alert
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {
      "alertname": "TestCriticalAlert",
      "severity": "critical",
      "component": "test"
    },
    "annotations": {
      "summary": "Test critical alert - PagerDuty integration test",
      "action": "No action needed - this is a test"
    }
  }
]'
```

Check PagerDuty - you should receive a page!

### PagerDuty Best Practices

1. **Use separate services for different severities**
   - Critical → Pages on-call engineer
   - Warning → Creates low-priority incident

2. **Configure auto-resolution**
```yaml
pagerduty_configs:
  - send_resolved: true
```

3. **Add context links**
```yaml
pagerduty_configs:
  - links:
      - href: 'http://localhost:3000/d/polytrader-prod'
        text: 'View Grafana Dashboard'
```

---

## Email Integration

### Step 1: Get SMTP Credentials

**Gmail:**
1. Enable 2FA on your Google account
2. Go to https://myaccount.google.com/apppasswords
3. Generate "App Password" for "Mail"
4. Copy the 16-character password

**SendGrid:**
1. Sign up at https://sendgrid.com
2. Create an API key
3. Use `apikey` as username and API key as password

### Step 2: Configure AlertManager

Edit `monitoring/alertmanager.yml`:

```yaml
receivers:
  - name: 'email-critical'
    email_configs:
      - to: 'oncall@yourcompany.com'
        from: 'polytrader-alerts@yourcompany.com'
        smarthost: 'smtp.gmail.com:587'
        auth_username: 'your-email@gmail.com'
        auth_password: 'your-app-password'
        headers:
          Subject: 'CRITICAL: Polytrader Alert - {{ .GroupLabels.alertname }}'
        html: |
          <h2>🚨 Critical Alert</h2>
          <table>
            {{ range .Alerts }}
            <tr><td><strong>Alert:</strong></td><td>{{ .Labels.alertname }}</td></tr>
            <tr><td><strong>Severity:</strong></td><td>{{ .Labels.severity }}</td></tr>
            <tr><td><strong>Summary:</strong></td><td>{{ .Annotations.summary }}</td></tr>
            <tr><td><strong>Action:</strong></td><td>{{ .Annotations.action }}</td></tr>
            {{ end }}
          </table>
          <p><a href="http://localhost:3000">View Grafana Dashboard</a></p>
        send_resolved: true
```

### Step 3: Test Email

```bash
docker-compose restart alertmanager

# Send test alert
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {
      "alertname": "EmailTest",
      "severity": "warning"
    },
    "annotations": {
      "summary": "Email integration test"
    }
  }
]'
```

### Email Best Practices

1. **Use HTML for better formatting**
2. **Include direct links to dashboards**
3. **Add filtering rules** (e.g., Gmail labels)
4. **Don't send too many emails** (use grouping)

---

## Microsoft Teams Integration

### Step 1: Create Incoming Webhook

1. Open Microsoft Teams
2. Go to the channel for alerts
3. Click "..." → **Connectors**
4. Search for "Incoming Webhook"
5. Click **Configure**
6. Name it "Polytrader Alerts"
7. Copy the webhook URL

### Step 2: Use AlertManager Webhook

Edit `monitoring/alertmanager.yml`:

```yaml
receivers:
  - name: 'teams'
    webhook_configs:
      - url: 'YOUR_TEAMS_WEBHOOK_URL'
        send_resolved: true
        http_config:
          bearer_token: ''
        max_alerts: 0
```

### Step 3: Format Messages for Teams

Teams uses a different format. You'll need a webhook proxy or use this template:

```yaml
webhook_configs:
  - url: 'YOUR_TEAMS_WEBHOOK_URL'
    http_config:
      headers:
        Content-Type: 'application/json'
```

---

## Discord Integration

### Step 1: Create Discord Webhook

1. Open Discord
2. Go to Server Settings → Integrations
3. Click "Webhooks"
4. Click "New Webhook"
5. Name it "Polytrader Alerts"
6. Select channel
7. Copy webhook URL

### Step 2: Configure AlertManager

```yaml
receivers:
  - name: 'discord'
    webhook_configs:
      - url: 'YOUR_DISCORD_WEBHOOK_URL/slack'  # Add /slack to use Slack format
        send_resolved: true
```

Discord webhooks support Slack format, so you can use the same config as Slack!

---

## Custom Webhook Integration

### Generic Webhook Receiver

```yaml
receivers:
  - name: 'custom-webhook'
    webhook_configs:
      - url: 'https://your-service.com/webhooks/polytrader'
        send_resolved: true
        http_config:
          bearer_token: 'your-secret-token'
        max_alerts: 0
```

### Webhook Payload

AlertManager sends this JSON:

```json
{
  "version": "4",
  "groupKey": "{}:{alertname=\"TestAlert\"}",
  "status": "firing",
  "receiver": "custom-webhook",
  "groupLabels": {
    "alertname": "TestAlert"
  },
  "commonLabels": {
    "alertname": "TestAlert",
    "severity": "warning"
  },
  "commonAnnotations": {
    "summary": "Test alert summary"
  },
  "externalURL": "http://localhost:9093",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "TestAlert",
        "severity": "warning"
      },
      "annotations": {
        "summary": "Test alert summary"
      },
      "startsAt": "2026-01-20T12:00:00Z",
      "endsAt": "0001-01-01T00:00:00Z"
    }
  ]
}
```

### Example Webhook Handler (Python)

```python
from flask import Flask, request
import requests

app = Flask(__name__)

@app.route('/webhooks/polytrader', methods=['POST'])
def handle_alert():
    data = request.json
    
    # Extract alert info
    status = data['status']
    alerts = data['alerts']
    
    for alert in alerts:
        alert_name = alert['labels']['alertname']
        severity = alert['labels'].get('severity', 'unknown')
        summary = alert['annotations'].get('summary', 'No summary')
        
        # Send to your system
        print(f"[{severity.upper()}] {alert_name}: {summary}")
        
        # Forward to other systems
        if severity == 'critical':
            send_to_ticketing_system(alert)
    
    return {'status': 'ok'}, 200

def send_to_ticketing_system(alert):
    # Your custom logic here
    pass

if __name__ == '__main__':
    app.run(port=5000)
```

---

## Testing All Integrations

### Comprehensive Test Script

```bash
#!/bin/bash

echo "Testing all notification channels..."

# Test Slack
echo "1. Testing Slack..."
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {"alertname": "SlackTest", "severity": "warning"},
    "annotations": {"summary": "Slack integration test"}
  }
]'

sleep 5

# Test PagerDuty
echo "2. Testing PagerDuty..."
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {"alertname": "PagerDutyTest", "severity": "critical"},
    "annotations": {"summary": "PagerDuty integration test"}
  }
]'

sleep 5

# Test Email
echo "3. Testing Email..."
curl -XPOST http://localhost:9093/api/v1/alerts -d '[
  {
    "labels": {"alertname": "EmailTest", "severity": "warning"},
    "annotations": {"summary": "Email integration test"}
  }
]'

echo "Tests complete! Check your notification channels."
```

---

## Troubleshooting

### Slack Not Receiving Alerts

```bash
# Check AlertManager logs
docker logs polytrader-alertmanager

# Test webhook directly
curl -X POST -H 'Content-type: application/json' \
  --data '{"text":"Test message"}' \
  YOUR_SLACK_WEBHOOK_URL

# Verify config
curl http://localhost:9093/api/v1/status | jq
```

### PagerDuty Not Creating Incidents

```bash
# Check logs
docker logs polytrader-alertmanager | grep pagerduty

# Verify integration key
# Make sure it's the Integration Key, not API key

# Test PagerDuty Events API directly
curl -X POST https://events.pagerduty.com/v2/enqueue \
  -H 'Content-Type: application/json' \
  -d '{
    "routing_key": "YOUR_INTEGRATION_KEY",
    "event_action": "trigger",
    "payload": {
      "summary": "Test from curl",
      "severity": "error",
      "source": "test"
    }
  }'
```

### Email Not Sending

```bash
# Check SMTP settings
docker logs polytrader-alertmanager | grep email

# Test SMTP connection
telnet smtp.gmail.com 587

# Common issues:
# - Wrong app password (not regular password)
# - 2FA not enabled
# - "Less secure apps" needs to be enabled (Gmail)
```

---

## Best Practices

### 1. Alert Fatigue Prevention

```yaml
# Group alerts
route:
  group_by: ['alertname', 'severity']
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 12h

# Inhibit warnings when critical fires
inhibit_rules:
  - source_match:
      severity: critical
    target_match:
      severity: warning
    equal: ['alertname']
```

### 2. Time-based Routing

```yaml
# Different routing during business hours vs after hours
route:
  routes:
    - match_re:
        time: '^(Mon|Tue|Wed|Thu|Fri) (09|10|11|12|13|14|15|16|17):'
      receiver: 'slack-only'
    - match:
        severity: critical
      receiver: 'pagerduty'
```

### 3. Severity Levels

- **Critical**: Page on-call engineer immediately
- **Warning**: Slack notification, create ticket
- **Info**: Log only, daily summary email

### 4. Notification Channels

| Channel | Use Case | Response Time |
|---------|----------|---------------|
| PagerDuty | Critical alerts only | <5 minutes |
| Slack | All alerts | <15 minutes |
| Email | Daily summaries | Next business day |
| Webhook | Integration with other systems | Automated |

---

## Summary Checklist

- [ ] Slack webhook created and tested
- [ ] PagerDuty integration configured (if using)
- [ ] Email SMTP configured and tested
- [ ] AlertManager restarted with new config
- [ ] Test alerts sent to all channels
- [ ] Routing rules configured
- [ ] Inhibition rules set up
- [ ] Team members added to notification channels
- [ ] Documentation updated with contact info

---

**Configuration time**: 15-30 minutes per integration  
**Testing time**: 5 minutes  
**Total setup**: ~1 hour for all integrations

Now your team will be notified of any issues 24/7! 🔔
