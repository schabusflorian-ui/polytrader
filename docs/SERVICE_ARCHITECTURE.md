# Service Architecture

Ground truth list of all services in Polytrader deployment.

*Auto-generated from docker-compose.yml on 2026-02-20*

## Service Overview

| Service | Type | Port | Purpose |
|---------|------|------|---------|
| api | Application | 8000 | REST API endpoints |
| trading-loop | Application | - | Trading orchestration |
| data-collection | Application | - | Market data ingestion |
| postgres | Data | 5432 (localhost only) | TimescaleDB database |
| redis | Data | 6379 (localhost only) | Cache and session store |
| backup | Data | - | Database backup scheduler |
| prometheus | Monitoring | 9090 (localhost only) | Metrics collection |
| alertmanager | Monitoring | 9093 (localhost only) | Alert routing |
| grafana | Monitoring | 3000 | Dashboards and visualization |
| otel-collector | Monitoring | 4317, 4318, 8889 (localhost only) | OpenTelemetry collection |
| jaeger | Monitoring | 16686, 14268 (localhost only) | Distributed tracing |

---

## Application Services

### api

- **Container**: polytrader-api
- **Image**: polytrader:latest (custom build)
- **Port**: 8000 (exposed)
- **Command**: `uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --workers 2 --log-level info`
- **Health Check**: `curl -f http://localhost:8000/health/live`
- **Health Check Interval**: 30s (timeout: 10s, retries: 3, start_period: 30s)
- **Depends On**: postgres (healthy), redis (healthy)
- **Networks**: frontend, backend
- **Volumes**:
  - `./logs:/app/logs`
  - `./data:/app/data`
- **Resource Limits**: 2 CPUs, 2G memory
- **Resource Reservations**: 0.5 CPUs, 512M memory
- **Purpose**: REST API for all external/internal communication. Handles HTTP requests, authentication, and serves as the primary interface for clients.

### trading-loop

> **Note:** The docker-compose service is named `trading-loop`. The corresponding Railway service is named `paper-trading`.

- **Container**: polytrader-trading
- **Image**: polytrader:latest (custom build)
- **Port**: None (internal only)
- **Command**: `python -m polytrader.orchestration.trading_loop`
- **Health Check**: File-based heartbeat (`/app/state/heartbeat`, must be updated within 300s)
- **Health Check Interval**: 60s (timeout: 10s, retries: 3, start_period: 60s)
- **Depends On**: api (healthy), postgres (healthy), redis (healthy)
- **Networks**: backend
- **Volumes**:
  - `./logs:/app/logs`
  - `./data:/app/data`
  - `trading-state:/app/state`
- **Resource Limits**: 3 CPUs, 4G memory
- **Resource Reservations**: 1 CPU, 1G memory
- **Purpose**: Main trading loop execution. Orchestrates signal generation, risk checks, and order execution. Core trading logic runs here.

### data-collection

- **Container**: polytrader-collection
- **Image**: polytrader:latest (custom build)
- **Port**: None (internal only)
- **Command**: `python scripts/core/start/start_unified_collection.py --ohlcv-limit 200 --orderbook-limit 100 --ohlcv-interval 5 --orderbook-interval 300`
- **Health Check**: File-based heartbeat (`/app/logs/collection_heartbeat`, must be updated within 600s)
- **Health Check Interval**: 120s (timeout: 10s, retries: 3, start_period: 120s)
- **Depends On**: postgres (healthy)
- **Networks**: backend
- **Volumes**:
  - `./logs:/app/logs`
  - `./data:/app/data`
- **Resource Limits**: 2 CPUs, 2G memory
- **Resource Reservations**: 0.5 CPUs, 512M memory
- **Purpose**: Market data ingestion and storage. Collects OHLCV data (every 5s, limit 200) and orderbook snapshots (every 300s, limit 100).

---

## Data Services

### postgres

- **Container**: polytrader-postgres
- **Image**: timescale/timescaledb:latest-pg15
- **Port**: 5432 (localhost only: `127.0.0.1:5432:5432`)
- **Health Check**: `pg_isready -U ${POSTGRES_USER:-polytrader}`
- **Health Check Interval**: 10s (timeout: 5s, retries: 5)
- **Networks**: database, backend
- **Volumes**:
  - `postgres-data:/var/lib/postgresql/data`
  - `./migrations:/docker-entrypoint-initdb.d:ro`
  - `./backups:/backups`
- **Resource Limits**: 2 CPUs, 4G memory
- **Resource Reservations**: 0.5 CPUs, 1G memory
- **Environment Variables**:
  - `POSTGRES_USER` (default: polytrader)
  - `POSTGRES_PASSWORD` (required)
  - `POSTGRES_DB` (default: polytrader)
- **Purpose**: Primary database with TimescaleDB time-series optimization. Stores all persistent data including market data, positions, trades, and system state.

### redis

- **Container**: polytrader-redis
- **Image**: redis:7-alpine
- **Port**: 6379 (localhost only: `127.0.0.1:6379:6379`)
- **Command**: `redis-server --appendonly yes --maxmemory 512mb --maxmemory-policy allkeys-lru`
- **Health Check**: `redis-cli ping`
- **Health Check Interval**: 10s (timeout: 5s, retries: 5)
- **Networks**: database, backend
- **Volumes**:
  - `redis-data:/data`
- **Resource Limits**: 1 CPU, 1G memory
- **Resource Reservations**: 0.25 CPUs, 256M memory
- **Purpose**: Caching, session storage, distributed locks. Uses LRU eviction with 512MB memory limit.

### backup

- **Container**: polytrader-backup
- **Image**: polytrader:latest (custom build)
- **Port**: None
- **Command**: Daily backup loop (runs every 86400s / 24h)
  - Executes: `python /app/scripts/backup/backup_database.py --output /backups --type full`
  - Cleanup: `python /app/scripts/backup/backup_database.py --cleanup --output /backups --retention-days 7`
- **Depends On**: postgres (healthy)
- **Networks**: database
- **Volumes**:
  - `./backups:/backups`
  - `./scripts/backup:/app/scripts/backup:ro`
- **Resource Limits**: 1 CPU, 1G memory
- **Resource Reservations**: 0.1 CPUs, 128M memory
- **Environment Variables**:
  - `DATABASE_URL`
  - `SLACK_WEBHOOK_URL` (optional, for notifications)
  - `BACKUP_BACKEND` (default: local)
  - `BACKUP_BUCKET` (optional, for cloud storage)
- **Purpose**: Automated database backup service. Runs daily full backups with 7-day retention.

---

## Monitoring Services

### prometheus

- **Container**: polytrader-prometheus
- **Image**: prom/prometheus:latest
- **Port**: 9090 (localhost only: `127.0.0.1:9090:9090`)
- **Command**:
  - `--config.file=/etc/prometheus/prometheus.yml`
  - `--storage.tsdb.path=/prometheus`
  - `--storage.tsdb.retention.time=30d`
  - `--web.enable-lifecycle`
- **Networks**: monitoring, backend
- **Volumes**:
  - `./monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro`
  - `./monitoring/prometheus_alerts.yml:/etc/prometheus/prometheus_alerts.yml:ro`
  - `prometheus-data:/prometheus`
- **Resource Limits**: 1 CPU, 2G memory
- **Resource Reservations**: 0.25 CPUs, 512M memory
- **Purpose**: Metrics collection and storage. Scrapes metrics from all services, stores for 30 days, and evaluates alerting rules.

### alertmanager

- **Container**: polytrader-alertmanager
- **Image**: prom/alertmanager:latest
- **Port**: 9093 (localhost only: `127.0.0.1:9093:9093`)
- **Command**:
  - `--config.file=/etc/alertmanager/alertmanager.yml`
  - `--storage.path=/alertmanager`
- **Networks**: monitoring
- **Volumes**:
  - `./monitoring/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro`
  - `alertmanager-data:/alertmanager`
- **Resource Limits**: 0.5 CPUs, 512M memory
- **Resource Reservations**: 0.1 CPUs, 128M memory
- **Purpose**: Alert routing and notification management. Receives alerts from Prometheus and routes to configured receivers (Slack, email, etc.).

### grafana

- **Container**: polytrader-grafana
- **Image**: grafana/grafana:latest
- **Port**: 3000 (exposed to all interfaces)
- **Depends On**: prometheus
- **Networks**: monitoring, frontend
- **Volumes**:
  - `grafana-data:/var/lib/grafana`
  - `./monitoring/grafana-datasources.yml:/etc/grafana/provisioning/datasources/datasources.yml:ro`
  - `./grafana/provisioning/dashboards/dashboard.yml:/etc/grafana/provisioning/dashboards/dashboard.yml:ro`
  - `./grafana/dashboards:/etc/grafana/provisioning/dashboards/json:ro`
- **Resource Limits**: 1 CPU, 1G memory
- **Resource Reservations**: 0.25 CPUs, 256M memory
- **Environment Variables**:
  - `GF_SECURITY_ADMIN_USER` (default: admin)
  - `GF_SECURITY_ADMIN_PASSWORD` (required)
  - `GF_USERS_ALLOW_SIGN_UP=false`
  - `GF_SERVER_ROOT_URL` (default: http://localhost:3000)
  - `GF_INSTALL_PLUGINS=grafana-piechart-panel`
- **Purpose**: Dashboards and visualization. Provides pre-configured dashboards for trading metrics, system health, and performance monitoring.

### otel-collector

- **Container**: polytrader-otel
- **Image**: otel/opentelemetry-collector-contrib:latest
- **Command**: `--config=/etc/otel/config.yaml`
- **Ports** (localhost only):
  - 4317 - OTLP gRPC receiver
  - 4318 - OTLP HTTP receiver
  - 8889 - Prometheus metrics exporter
- **Networks**: monitoring, backend
- **Volumes**:
  - `./config/otel-collector-config.yaml:/etc/otel/config.yaml:ro`
- **Resource Limits**: 0.5 CPUs, 512M memory
- **Resource Reservations**: 0.1 CPUs, 128M memory
- **Purpose**: OpenTelemetry collection and processing. Receives traces and metrics from application services, processes them, and exports to backends (Jaeger, Prometheus).

### jaeger

- **Container**: polytrader-jaeger
- **Image**: jaegertracing/all-in-one:latest
- **Ports** (localhost only):
  - 16686 - Jaeger UI
  - 14268 - Jaeger collector HTTP
- **Networks**: monitoring
- **Environment Variables**:
  - `COLLECTOR_ZIPKIN_HOST_PORT=:9411`
- **Resource Limits**: 1 CPU, 1G memory
- **Resource Reservations**: 0.25 CPUs, 256M memory
- **Purpose**: Distributed tracing backend. Stores and visualizes traces for debugging request flows across services.

---

## Networks

| Network | Type | Subnet | Purpose |
|---------|------|--------|---------|
| frontend | bridge | 172.20.0.0/24 | Public-facing services (api, grafana) |
| backend | bridge (internal) | 172.21.0.0/24 | Internal service communication |
| database | bridge (internal) | 172.22.0.0/24 | Isolated database access |
| monitoring | bridge | 172.23.0.0/24 | Observability stack |

**Network Isolation:**
- `backend` and `database` networks are marked as `internal: true`, preventing external access
- Services on `frontend` network can be reached from outside the Docker network
- Database services are isolated to `database` network for security

---

## Volumes

| Volume | Driver | Used By | Purpose |
|--------|--------|---------|---------|
| postgres-data | local | postgres | PostgreSQL data persistence |
| redis-data | local | redis | Redis AOF persistence |
| prometheus-data | local | prometheus | Metrics storage (30d retention) |
| alertmanager-data | local | alertmanager | Alert state persistence |
| grafana-data | local | grafana | Dashboard and user data |
| trading-state | local | trading-loop | Trading loop state and heartbeat |

---

## Health Checks Summary

| Service | Check Method | Interval | Timeout | Retries | Start Period |
|---------|--------------|----------|---------|---------|--------------|
| api | HTTP GET /health/live | 30s | 10s | 3 | 30s |
| trading-loop | File heartbeat (300s max age) | 60s | 10s | 3 | 60s |
| data-collection | File heartbeat (600s max age) | 120s | 10s | 3 | 120s |
| postgres | pg_isready | 10s | 5s | 5 | - |
| redis | redis-cli ping | 10s | 5s | 5 | - |

---

## Service Dependencies

```
                    +-----------+
                    |  grafana  |
                    +-----+-----+
                          |
                    +-----v-----+
                    | prometheus|
                    +-----+-----+
                          |
    +--------+      +-----v-----+      +---------+
    | jaeger |<-----| otel-coll |      | alertmgr|
    +--------+      +-----------+      +---------+
                          ^
                          |
+-------------------------+-------------------------+
|                         |                         |
v                         v                         v
+-------+           +-----------+           +---------------+
|  api  |<----------| trading   |           | data-         |
+---+---+           |   loop    |           | collection    |
    |               +-----+-----+           +-------+-------+
    |                     |                         |
    +----------+----------+-------------------------+
               |
        +------v------+
        |   postgres  |<--------+--------+
        +------+------+         |        |
               |            +---+---+  +-+------+
        +------v------+     | redis |  | backup |
        |   redis     |     +-------+  +--------+
        +-------------+
```

---

## Environment Variables

### Required (must be set in .env)

| Variable | Used By | Description |
|----------|---------|-------------|
| POSTGRES_PASSWORD | postgres, api, trading-loop, data-collection, backup | Database password |
| GRAFANA_ADMIN_PASSWORD | grafana | Grafana admin password |

### Optional (with defaults)

| Variable | Default | Used By | Description |
|----------|---------|---------|-------------|
| POSTGRES_USER | polytrader | postgres, api, trading-loop, data-collection, backup | Database user |
| POSTGRES_DB | polytrader | postgres, api, trading-loop, data-collection, backup | Database name |
| PAPER_TRADING | true | api, trading-loop | Enable paper trading mode |
| ENABLE_LIVE_TRADING | false | api, trading-loop | Enable live trading |
| GRAFANA_ADMIN_USER | admin | grafana | Grafana admin username |
| GRAFANA_ROOT_URL | http://localhost:3000 | grafana | Grafana external URL |
| SLACK_WEBHOOK_URL | - | backup | Slack notifications for backups |
| BACKUP_BACKEND | local | backup | Backup storage backend |
| BACKUP_BUCKET | - | backup | Cloud storage bucket for backups |

---

## Quick Reference

### Start All Services
```bash
docker-compose up -d
```

### Start Specific Services
```bash
docker-compose up -d api trading-loop
```

### View Logs
```bash
docker-compose logs -f api
docker-compose logs -f trading-loop
```

### Stop All Services
```bash
docker-compose down
```

### Check Service Health
```bash
docker-compose ps
docker inspect polytrader-api --format='{{.State.Health.Status}}'
```
