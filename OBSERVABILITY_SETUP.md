# Observability Setup Guide

Complete guide for setting up observability stack (Prometheus, Grafana, OpenTelemetry) for Polytrader.

## Prerequisites

- Docker and Docker Compose installed
- Polytrader API running on port 8000
- Database configured and running

## Quick Start

### 1. Start Observability Stack

```bash
docker-compose -f docker-compose.observability.yml up -d
```

This starts:
- **Prometheus** on http://localhost:9090
- **Grafana** on http://localhost:3001 (admin/admin)
- **OTEL Collector** on ports 4317 (gRPC) and 4318 (HTTP)

### 2. Verify Services

```bash
# Check Prometheus
curl http://localhost:9090/-/healthy

# Check Grafana
curl http://localhost:3001/api/health

# Check OTEL Collector
curl http://localhost:4318/v1/traces
```

### 3. Access Dashboards

- **Grafana**: http://localhost:3001
  - Login: admin / admin
  - Dashboards are auto-provisioned from `grafana/dashboards/`

- **Prometheus**: http://localhost:9090
  - View metrics: http://localhost:9090/graph
  - View alerts: http://localhost:9090/alerts

## Configuration

### Environment Variables

Add to your `.env` file:

```bash
# OpenTelemetry
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
OTEL_SERVICE_NAME=polytrader
OTEL_TRACES_SAMPLER=always_on
OTEL_TRACES_SAMPLER_ARG=1.0

# Prometheus (optional, defaults in docker-compose)
PROMETHEUS_PORT=9090

# Grafana (optional)
GRAFANA_PORT=3001
GRAFANA_ADMIN_PASSWORD=admin
```

### Prometheus Configuration

Edit `config/prometheus.yml` to adjust:
- Scrape interval (default: 15s)
- Target host (default: host.docker.internal:8000)
- Alert rules location

### Grafana Dashboards

Dashboards are automatically provisioned from `grafana/dashboards/`:
- `trading-overview.json` - High-level trading metrics
- `strategy-performance.json` - Strategy-specific metrics
- `system-health.json` - System health and errors
- `latency-analysis.json` - Latency breakdowns
- `slippage-monitoring.json` - Slippage tracking

## Alerting

### Prometheus Alert Rules

Alert rules are defined in `config/prometheus_alerts.yml`:
- Strategy circuit breaker alerts
- High error rate alerts
- High latency alerts
- Performance degradation alerts
- Database connection alerts
- Slippage alerts

### In-App Alerts

Alerts are automatically created in the database when Prometheus alerts fire. Access them via:
- Frontend: http://localhost:3000/alerts
- API: `GET /api/alerts`

### Webhook Configuration (Optional)

To receive Prometheus alerts as in-app notifications, configure Prometheus to send webhooks:

```yaml
# In prometheus.yml (if using Alertmanager)
alerting:
  alertmanagers:
    - static_configs:
        - targets: ['localhost:9093']  # Alertmanager
```

Then configure Alertmanager to send webhooks to:
```
http://localhost:8000/api/prometheus/webhook
```

## OpenTelemetry Tracing

### Instrumentation

Tracing is automatically enabled when the API starts. It instruments:
- FastAPI endpoints
- SQLAlchemy queries
- HTTPX requests

### Custom Spans

Add custom spans in your code:

```python
from polytrader.observability.tracing import get_tracer

tracer = get_tracer(__name__)

with tracer.start_as_current_span("strategy_analysis") as span:
    span.set_attribute("strategy.name", strategy_name)
    span.set_attribute("market.id", market_id)
    # ... your code ...
```

### Viewing Traces

Traces are exported to OTEL Collector. To view them:
1. Use Jaeger (optional, add to docker-compose)
2. Use Grafana Tempo (optional)
3. Check OTEL Collector logs: `docker logs polytrader-otel-collector`

## Troubleshooting

### Prometheus Not Scraping

1. Check if API is running: `curl http://localhost:8000/api/metrics`
2. Check Prometheus targets: http://localhost:9090/targets
3. Verify host.docker.internal resolves (use `localhost:8000` on Linux)

### Grafana No Data

1. Check datasource: http://localhost:3001/connections/datasources
2. Verify Prometheus is accessible from Grafana
3. Check dashboard queries in Grafana UI

### OpenTelemetry Not Working

1. Check OTEL Collector logs: `docker logs polytrader-otel-collector`
2. Verify endpoint: `echo $OTEL_EXPORTER_OTLP_ENDPOINT`
3. Check API logs for OpenTelemetry setup messages

### Alerts Not Appearing

1. Check Prometheus alerts: http://localhost:9090/alerts
2. Verify alert rules are loaded
3. Check database for alerts: `SELECT * FROM alerts WHERE resolved = false;`
4. Test webhook: `curl -X POST http://localhost:8000/api/prometheus/webhook/test`

## Production Considerations

For production deployment:

1. **Security**: 
   - Change Grafana admin password
   - Use authentication for Prometheus
   - Secure OTEL Collector endpoints

2. **Performance**:
   - Adjust trace sampling rate (10% recommended)
   - Configure Prometheus retention
   - Set up Grafana data retention

3. **High Availability**:
   - Run Prometheus in HA mode
   - Use remote storage for Prometheus
   - Backup Grafana dashboards

4. **Monitoring**:
   - Monitor Prometheus itself
   - Set up alerts for observability stack failures
   - Track resource usage

## Useful Commands

```bash
# View Prometheus logs
docker logs polytrader-prometheus

# View Grafana logs
docker logs polytrader-grafana

# View OTEL Collector logs
docker logs polytrader-otel-collector

# Restart services
docker-compose -f docker-compose.observability.yml restart

# Stop services
docker-compose -f docker-compose.observability.yml down

# View volumes
docker volume ls | grep polytrader
```
