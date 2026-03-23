# Polytrader Monitoring Setup

Complete monitoring setup for production deployment with Prometheus and Grafana.

---

## Quick Setup (Docker Compose)

### 1. Start Monitoring Stack

```bash
cd monitoring
docker-compose up -d
```

This starts:
- **Prometheus** on port 9090
- **Grafana** on port 3000
- **AlertManager** on port 9093

### 2. Access Dashboards

**Grafana**: http://localhost:3000
- Username: `admin`
- Password: `admin` (change on first login)

**Prometheus**: http://localhost:9090

**AlertManager**: http://localhost:9093

### 3. Import Dashboard

1. Open Grafana (http://localhost:3000)
2. Go to Dashboards → Import
3. Upload `grafana_dashboard.json`
4. Select Prometheus datasource
5. Click Import

---

## Manual Setup

### Prometheus Configuration

1. **Add Polytrader as scrape target**

Edit `prometheus.yml`:

```yaml
scrape_configs:
  - job_name: 'polytrader'
    static_configs:
      - targets: ['localhost:8000']
    metrics_path: '/api/metrics'
    scrape_interval: 15s
```

2. **Add alerting rules**

```yaml
rule_files:
  - 'prometheus_alerts.yml'
```

3. **Configure AlertManager**

```yaml
alerting:
  alertmanagers:
    - static_configs:
        - targets: ['localhost:9093']
```

4. **Restart Prometheus**

```bash
sudo systemctl restart prometheus
```

### AlertManager Configuration

Edit `alertmanager.yml`:

```yaml
global:
  resolve_timeout: 5m
  slack_api_url: 'YOUR_SLACK_WEBHOOK_URL'

route:
  group_by: ['alertname', 'severity']
  group_wait: 10s
  group_interval: 10s
  repeat_interval: 12h
  receiver: 'default'
  routes:
    - match:
        severity: critical
      receiver: 'critical'
      continue: true
    - match:
        severity: warning
      receiver: 'warning'

receivers:
  - name: 'default'
    slack_configs:
      - channel: '#polytrader-alerts'
        title: 'Polytrader Alert'
        text: '{{ range .Alerts }}{{ .Annotations.summary }}{{ end }}'

  - name: 'critical'
    slack_configs:
      - channel: '#polytrader-critical'
        title: '🚨 CRITICAL: Polytrader Alert'
        text: '{{ range .Alerts }}{{ .Annotations.summary }}\n{{ .Annotations.description }}\nAction: {{ .Annotations.action }}{{ end }}'
    pagerduty_configs:
      - service_key: 'YOUR_PAGERDUTY_KEY'

  - name: 'warning'
    slack_configs:
      - channel: '#polytrader-alerts'
        title: '⚠️ WARNING: Polytrader Alert'
        text: '{{ range .Alerts }}{{ .Annotations.summary }}{{ end }}'
```

---

## Alerts Reference

### Critical Alerts (Immediate Action Required)

| Alert | Threshold | Action |
|-------|-----------|--------|
| **PolytraderDown** | System down for 1+ min | Check service status |
| **DatabaseConnectionPoolExhausted** | Pool >90% for 5+ min | Increase pool or fix leaks |
| **CircuitBreakerOpen** | API circuit breaker open 2+ min | Check API health |
| **HighErrorRate** | >10 errors/sec for 5+ min | Check application logs |
| **TradingLoopStuck** | No cycle for 5+ min | Restart trading loop |

### Warning Alerts (Monitor & Plan Action)

| Alert | Threshold | Action |
|-------|-----------|--------|
| **HighDatabaseLatency** | P95 >100ms for 10+ min | Review slow queries |
| **HighSignalGenerationLatency** | P95 >2s for 10+ min | Optimize strategies |
| **LowCacheHitRate** | <50% for 15+ min | Review cache settings |
| **HighAPIErrorRate** | >1 error/sec for 10+ min | Check API status |
| **HighSlippage** | Avg >5% for 15+ min | Review order sizing |
| **MemoryUsageHigh** | >3.5GB for 10+ min | Run memory profiler |

### Business Alerts

| Alert | Threshold | Action |
|-------|-----------|--------|
| **NoOrdersPlaced** | 0 orders for 2+ hours | Check trading config |
| **LowOrderFillRate** | <50% for 1+ hour | Review pricing |
| **AgentLowICScore** | IC <0.05 for 24+ hours | Review agent performance |
| **AgentNegativeReturns** | Negative for 24+ hours | Consider disabling agent |

---

## Dashboard Panels

### System Health
- **System Status**: Overall system up/down
- **DB Pool Utilization**: Connection pool usage
- **Error Rate**: Errors per second
- **Memory Usage**: Application memory consumption

### Trading Performance
- **Total PnL**: Cumulative profit/loss
- **Order Flow**: Orders placed vs filled
- **Slippage**: Average execution slippage
- **Fill Rate**: Percentage of orders filled

### Latency Metrics
- **Signal Generation**: p50, p95, p99 latencies
- **Database Queries**: Query duration percentiles
- **API Calls**: External API latency

### Agent Performance
- **Agent PnL**: Per-agent profit/loss
- **IC Scores**: Information coefficient by agent
- **Signal Count**: Signals generated per agent
- **Win Rate**: Successful trades by agent

### API Health
- **Circuit Breaker Status**: State of all circuit breakers
- **Rate Limiter Utilization**: Rate limit usage
- **API Error Rate**: Errors by API endpoint

---

## Maintenance

### Daily
- Review dashboard for anomalies
- Check for active alerts
- Verify all metrics are reporting

### Weekly
- Review alert history
- Tune alert thresholds if needed
- Check disk space for metrics storage

### Monthly
- Archive old metrics (>90 days)
- Review and update dashboards
- Optimize slow queries identified

---

## Troubleshooting

### Metrics Not Showing

```bash
# Check if Polytrader is exposing metrics
curl http://localhost:8000/api/metrics

# Check Prometheus targets
curl http://localhost:9090/api/v1/targets

# Check Prometheus logs
docker logs prometheus
```

### Alerts Not Firing

```bash
# Check if Prometheus loaded alert rules
curl http://localhost:9090/api/v1/rules

# Check AlertManager
curl http://localhost:9093/api/v1/status

# Test alert manually
curl -XPOST http://localhost:9093/api/v1/alerts -d '[{"labels":{"alertname":"test"}}]'
```

### Grafana Dashboard Issues

```bash
# Check Grafana datasource
curl http://localhost:3000/api/datasources

# Check Grafana logs
docker logs grafana
```

---

## Advanced Configuration

### High Availability

For production, run multiple Prometheus instances:

```yaml
# prometheus-ha.yml
global:
  external_labels:
    cluster: 'polytrader-prod'
    replica: '1'  # Change for each instance

remote_write:
  - url: 'http://thanos-receive:19291/api/v1/receive'
```

### Long-term Storage (Thanos)

For metrics retention >90 days:

```bash
docker-compose -f docker-compose-thanos.yml up -d
```

### Custom Metrics

Add custom metrics in your code:

```python
from prometheus_client import Counter, Histogram

custom_metric = Counter('polytrader_custom_total', 'Custom metric description')
custom_metric.inc()

latency_metric = Histogram('polytrader_custom_duration_seconds', 'Custom latency')
with latency_metric.time():
    # Your code here
    pass
```

---

## Integration with Existing Tools

### Datadog

```yaml
# datadog.yml
logs:
  - type: file
    path: /opt/polytrader/logs/*.log
    service: polytrader
    source: python

apm_config:
  enabled: true
  env: production
```

### New Relic

```python
# Add to your application
import newrelic.agent
newrelic.agent.initialize('newrelic.ini')
```

### Sentry

```python
# Add to your application
import sentry_sdk
sentry_sdk.init(dsn="YOUR_SENTRY_DSN")
```

---

## Cost Optimization

### Metric Retention

```yaml
# Reduce retention for cost savings
global:
  storage:
    tsdb:
      retention:
        time: 30d  # Default: 15d
        size: 10GB
```

### Sampling

```yaml
# Sample high-cardinality metrics
metric_relabel_configs:
  - source_labels: [__name__]
    regex: 'polytrader_.*_bucket'
    action: drop
    sample_limit: 1000
```

---

## Files in this Directory

- `README.md` - This file
- `prometheus_alerts.yml` - Alerting rules for Prometheus
- `grafana_dashboard.json` - Pre-built Grafana dashboard
- `docker-compose.yml` - Docker Compose setup for monitoring stack
- `alertmanager.yml` - AlertManager configuration
- `prometheus.yml` - Prometheus configuration

---

**Setup Time**: ~15 minutes  
**Maintenance**: Minimal (mostly automated)  
**Cost**: Free (self-hosted) or $50-200/month (managed services)
