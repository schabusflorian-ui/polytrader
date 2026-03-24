# Polytrader Deployment Runbook

**Version**: 1.0  
**Last Updated**: 2026-01-20  
**Maintainer**: Infrastructure Team

---

## Table of Contents

1. [Pre-Deployment Checklist](#pre-deployment-checklist)
2. [Environment Setup](#environment-setup)
3. [Database Setup](#database-setup)
4. [Application Deployment](#application-deployment)
5. [Post-Deployment Verification](#post-deployment-verification)
6. [Monitoring Setup](#monitoring-setup)
7. [Troubleshooting](#troubleshooting)
8. [Rollback Procedures](#rollback-procedures)
9. [Operational Procedures](#operational-procedures)

---

## Pre-Deployment Checklist

### Infrastructure Requirements

- [ ] PostgreSQL 14+ database server
- [ ] Python 3.11+ runtime
- [ ] 4GB+ RAM available
- [ ] 20GB+ disk space
- [ ] Network access to Polymarket APIs
- [ ] SSL certificates (if using HTTPS)

### Credentials Required

- [ ] Database connection string (`DATABASE_URL`)
- [ ] Polymarket API key (`BROKER_API_KEY`)
- [ ] Polymarket API secret (`BROKER_API_SECRET`)
- [ ] Polymarket API passphrase (`BROKER_API_PASSPHRASE`)
- [ ] Private key for wallet (`PRIVATE_KEY`)

### Configuration Files

- [ ] `.env` file with all required variables (see `docs/ENVIRONMENT_VARIABLES.md`)
- [ ] `pyproject.toml` with dependencies
- [ ] Database migration scripts ready

### Strategy-specific gates (before enabling paper/live)

- [ ] **Universa tail risk (`universa_tail_risk` / `tail_risk_optionality`):** Before enabling this strategy for paper or live trading, run the walk-forward and bias gate. Only proceed if exit code is 0:
  ```bash
  python3 scripts/backtest/run_universa_tail_risk_walk_forward.py
  ```
  Requirements: `overfitting_score < 1.5`, `bias_detection.is_valid()`, and (for full validation) ≥50 trades over ≥90 days. See [docs/UNIVERSA_TAIL_RISK_IMPLEMENTATION_PLAN.md](UNIVERSA_TAIL_RISK_IMPLEMENTATION_PLAN.md) and [docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md](UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md).

---

## Environment Setup

### 1. Clone Repository

```bash
git clone https://github.com/your-org/polytrader.git
cd polytrader
```

### 2. Create Virtual Environment

```bash
python3.11 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

### 3. Install Dependencies

```bash
# Install production dependencies
pip install --upgrade pip
pip install -e .

# Verify installation
python -c "import polytrader; print(polytrader.__version__)"
```

### 4. Configure Environment Variables

Create `.env` file in project root:

```bash
# Copy template
cp .env.example .env

# Edit with your values
nano .env
```

**Critical Variables** (see `docs/ENVIRONMENT_VARIABLES.md` for full list):

```env
# Database
DATABASE_URL=postgresql://user:password@localhost:5432/polytrader

# Polymarket API
BROKER_API_KEY=your_api_key
BROKER_API_SECRET=your_api_secret
BROKER_API_PASSPHRASE=your_passphrase

# Wallet
PRIVATE_KEY=your_private_key

# Trading
ENABLE_LIVE_TRADING=false  # Start with false!
MAX_POSITION_SIZE=100.0
RISK_PER_TRADE=0.02

# Logging
LOG_LEVEL=INFO
LOG_DIR=./logs
```

### 5. Validate Configuration

```bash
# Run startup validator
python -c "
import asyncio
from polytrader.core.startup_validator import StartupValidator

async def main():
    validator = StartupValidator()
    errors = await validator.validate_all()
    if errors:
        print('❌ Validation failed:')
        for error in errors:
            print(f'  - {error}')
        exit(1)
    else:
        print('✅ Configuration valid')

asyncio.run(main())
"
```

---

## Database Setup

### 1. Create Database

```bash
# Using psql
psql -U postgres -c "CREATE DATABASE polytrader;"
psql -U postgres -c "CREATE USER polytrader WITH PASSWORD 'your_password';"
psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE polytrader TO polytrader;"
```

### 2. Run Migrations

```bash
# Initialize Alembic (if not already done)
alembic init alembic

# Run migrations
alembic upgrade head
```

### 3. Verify Database Schema

```bash
python -c "
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    result = session.execute('SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = \'public\'')
    table_count = result.scalar()
    print(f'✅ Database has {table_count} tables')
"
```

### 4. Seed Initial Data (Optional)

```bash
# Fetch initial market data
python scripts/unified_backfill.py --limit 100

# Verify data
python scripts/verify_data_completeness.py
```

---

## Application Deployment

### Railway API service (recommended for Railway)

On Railway, the **api** service uses a single start command that runs bootstrap, migrations, then uvicorn so the container stays up with one process:

- **Start command:** `bash deployment/railway/start-api.sh`
- **Sequence:** Database bootstrap → migrations → `uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000}` (Railway sets `PORT=8080`)
- **Health check:** `GET /health/live` (timeout 120s). Background services (correlation, alerts, reconciliation) start 10s after startup so health can pass first.

Do not override the start command to run only bootstrap or only migrations; the script must end with `exec uvicorn` so the process stays alive. See `railway.toml` and `deployment/railway/start-api.sh`.

### Option 1: Direct Python Execution

```bash
# Start API server
uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --workers 4

# In separate terminal: Start trading loop
python -m polytrader.orchestration.trading_loop
```

### Option 2: Docker Deployment

```bash
# Build image
docker build -t polytrader:latest .

# Run container
docker run -d \
  --name polytrader \
  -p 8000:8000 \
  --env-file .env \
  -v $(pwd)/logs:/app/logs \
  polytrader:latest
```

### Option 3: Systemd Service (Linux)

Create `/etc/systemd/system/polytrader-api.service`:

```ini
[Unit]
Description=Polytrader API Server
After=network.target postgresql.service

[Service]
Type=simple
User=polytrader
WorkingDirectory=/opt/polytrader
Environment="PATH=/opt/polytrader/.venv/bin"
ExecStart=/opt/polytrader/.venv/bin/uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Create `/etc/systemd/system/polytrader-trading.service`:

```ini
[Unit]
Description=Polytrader Trading Loop
After=network.target postgresql.service polytrader-api.service

[Service]
Type=simple
User=polytrader
WorkingDirectory=/opt/polytrader
Environment="PATH=/opt/polytrader/.venv/bin"
ExecStart=/opt/polytrader/.venv/bin/python -m polytrader.orchestration.trading_loop
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start services:

```bash
sudo systemctl daemon-reload
sudo systemctl enable polytrader-api polytrader-trading
sudo systemctl start polytrader-api polytrader-trading
```

---

## Post-Deployment Verification

### 0. Run test suite (pre- or post-deploy)

Run the test suite to confirm the build is production-ready. Use the same Python and env as deployment (e.g. PostgreSQL available for integration tests).

```bash
# Full suite (unit + integration; requires PostgreSQL for integration tests)
pytest tests/ -v --tb=short --no-cov

# Unit + backtest only (no DB required for most)
pytest tests/unit/ tests/backtest/ tests/agents/ tests/strategies/ -v --tb=short --no-cov

# E2E market ID resolution (requires PostgreSQL with schema: markets, outcomes, orderbook_snapshots, positions)
pytest tests/integration/test_market_id_resolution_e2e.py -v --tb=short --no-cov
```

On Python 3.9, the suite is compatible; use `python3 -m pytest` if `pytest` is not on PATH.

### 1. Health Checks

```bash
# Check overall health
curl http://localhost:8000/health/

# Expected response:
# {
#   "status": "healthy",
#   "database": "healthy",
#   "gamma_api": "healthy",
#   "clob_api": "healthy",
#   "data_api": "healthy",
#   "websocket": "healthy"
# }

# Check database specifically
curl http://localhost:8000/health/database

# Check API circuit breakers
curl http://localhost:8000/health/apis
```

### 2. API Endpoints

```bash
# Test API is responding
curl http://localhost:8000/api/

# Check metrics endpoint
curl http://localhost:8000/api/metrics

# Check markets endpoint
curl http://localhost:8000/api/markets?limit=10
```

### 3. Database Connectivity

```bash
python -c "
import asyncio
from polytrader.data.storage import get_database

async def test():
    db = get_database()
    pool_status = db.get_pool_status()
    print(f'✅ Database pool: {pool_status}')
    
    async with db.async_session() as session:
        from sqlalchemy import text
        result = await session.execute(text('SELECT 1'))
        print('✅ Database query successful')

asyncio.run(test())
"
```

### 4. Agent Status

```bash
# Check agent competition status
curl http://localhost:8000/api/agents/competition/status

# Expected: All 6 agents registered and operational
```

### 5. Log Verification

```bash
# Check logs for errors
tail -f logs/polytrader.log

# Look for:
# - "startup_validation_successful"
# - "trading_orchestrator_initialized"
# - "agent_competition_started"
# - No ERROR or CRITICAL level messages
```

### 6. E2E Latency Validation

Validate end-to-end arbitrage path latency (WebSocket → detection → handler → execution) using tests and/or production logs.

**Run the full-stack E2E latency test** (requires PostgreSQL and test DB; use when validating after code changes):

```bash
pytest tests/integration/test_e2e_arbitrage_latency.py -v -s
```

This runs the full instrumented path (detector → handler with mocked execution) and asserts P95 and jitter against relaxed targets. For performance-only checks:

```bash
pytest tests/performance/test_e2e_latency.py -v -s -m performance
```

**Analyze E2E latency from production or staging logs** (no live APIs required):

```bash
# From a log file
python scripts/analyze_e2e_latency_from_logs.py --file logs/polytrader.log --targets

# From stdin (e.g. tail or grep)
tail -n 50000 logs/polytrader.log | python scripts/analyze_e2e_latency_from_logs.py --targets
```

The script filters for `e2e_trace_completed` or `arbitrage_e2e_latency_complete`, extracts `total_latency_ms`, and prints count, mean, P50/P95/P99, jitter. With `--targets` it compares against ARCHITECTURE.md targets (P95 &lt; 500 ms, jitter &lt; 100 ms).

---

## Monitoring Setup

### 1. Prometheus Metrics

Add to Prometheus configuration (`prometheus.yml`):

```yaml
scrape_configs:
  - job_name: 'polytrader'
    static_configs:
      - targets: ['localhost:8000']
    metrics_path: '/api/metrics'
    scrape_interval: 15s
```

### 2. Key Metrics to Monitor

**System Health:**
- `polytrader_health_status` - Overall system health
- `polytrader_database_pool_utilization` - Connection pool usage
- `polytrader_api_circuit_breaker_state` - API circuit breaker states

**Performance:**
- `polytrader_signal_generation_latency` - Signal generation time (p50, p95, p99)
- `polytrader_trade_planning_latency` - Trade planning time
- `polytrader_database_query_latency` - Database query time

**Trading:**
- `polytrader_orders_placed_total` - Total orders placed
- `polytrader_orders_filled_total` - Total orders filled
- `polytrader_pnl_total` - Total profit/loss
- `polytrader_slippage_average` - Average slippage

**Errors:**
- `polytrader_errors_total` - Total errors by type
- `polytrader_api_errors_total` - API errors by endpoint
- `polytrader_circuit_breaker_trips_total` - Circuit breaker trips

### 3. Alerting Rules

Create alerts for:

```yaml
groups:
  - name: polytrader_alerts
    rules:
      - alert: PolytraderDown
        expr: up{job="polytrader"} == 0
        for: 1m
        annotations:
          summary: "Polytrader is down"
      
      - alert: DatabasePoolExhausted
        expr: polytrader_database_pool_utilization > 0.9
        for: 5m
        annotations:
          summary: "Database connection pool nearly exhausted"
      
      - alert: CircuitBreakerOpen
        expr: polytrader_api_circuit_breaker_state{state="open"} == 1
        for: 2m
        annotations:
          summary: "API circuit breaker is open"
      
      - alert: HighErrorRate
        expr: rate(polytrader_errors_total[5m]) > 10
        for: 5m
        annotations:
          summary: "High error rate detected"
```

### 4. Log Aggregation

**Using ELK Stack:**

```bash
# Filebeat configuration
filebeat.inputs:
  - type: log
    enabled: true
    paths:
      - /opt/polytrader/logs/*.log
    json.keys_under_root: true
    json.add_error_key: true

output.elasticsearch:
  hosts: ["localhost:9200"]
```

**Using Loki:**

```bash
# Promtail configuration
clients:
  - url: http://localhost:3100/loki/api/v1/push

scrape_configs:
  - job_name: polytrader
    static_configs:
      - targets:
          - localhost
        labels:
          job: polytrader
          __path__: /opt/polytrader/logs/*.log
```

---

## Troubleshooting

### Common Issues

#### 1. Application Won't Start

**Symptoms:**
- ImportError or ModuleNotFoundError
- Configuration validation fails

**Diagnosis:**
```bash
# Check Python version
python --version  # Should be 3.11+

# Check dependencies
pip list | grep polytrader

# Check configuration
python -c "from polytrader.core.config import get_settings; print(get_settings())"
```

**Solutions:**
- Reinstall dependencies: `pip install -e .`
- Verify `.env` file exists and has correct values
- Check file permissions

#### 2. Railway: Safety or INFO logs not visible

**Symptoms:** Log analysis shows no "safety_controls_initialized", "order_submitted", or other INFO-level events.

**Cause:** On Railway the app defaults to **WARNING** level to stay under the 500 logs/sec limit, so INFO/DEBUG are dropped.

**Solutions:**
- To confirm safety is loaded: look for the **WARNING** event `safety_controls_ready` (emitted once at init).
- For full audit trail: set `RAILWAY_LOG_LEVEL=INFO` in the service's Railway variables. Use only for short-lived debugging; high-throughput services may hit rate limits. See `docs/ENVIRONMENT_VARIABLES.md` (§ RAILWAY_LOG_LEVEL).

#### 3. API unreachable (health / public URL times out)

**Symptoms:** `curl https://your-api.railway.app/health` or `/health/live` times out from your machine or from the MCP/browser fetch.

**Checks (no public response needed):**

1. **Railway dashboard → API service → Deployments**
   - Latest deployment status is **Active** (not Building, Crashed, or Restarting). If it keeps restarting, check Logs for crash/exit.

2. **Railway dashboard → API service → Logs**
   - Confirm sequence: `=== Starting Polytrader API ===` → bootstrap → migrations → `=== Starting uvicorn ===` → `Application startup complete` → `Uvicorn running on http://0.0.0.0:8080` (or `0.0.0.0:${PORT}`).
   - Then within ~120s you should see `GET /health/live HTTP/1.1 200` (Railway’s healthcheck). If that never appears, the healthcheck may be failing and Railway may not route traffic.

3. **Railway dashboard → API service → Settings → Networking / Domains**
   - Ensure a **public domain** is set (e.g. **Generate Domain** or a custom domain). If there is no public domain, the service is only reachable inside Railway; external `curl` will always time out.
   - Copy the **exact public URL** (e.g. `https://api-xxxx.up.railway.app`) and test that in the browser or `curl`; the URL in docs may be outdated or for another environment.

4. **Port and host**
   - Start command uses `deployment/railway/start-api.sh`, which runs `uvicorn ... --host 0.0.0.0 --port ${PORT:-8000}`. Railway injects `PORT` (often 8080). No change needed if logs show `0.0.0.0:8080`.

5. **Health from inside Railway (optional)**
   - With Railway CLI: `railway run --service api curl -s http://localhost:$PORT/health/live` (or use the numeric port from logs). If this returns 200, the process is listening; the issue is then public networking or URL.

**Summary:** If logs show startup and `GET /health/live 200`, the service is running. Timeouts from outside are usually due to no public domain or using the wrong public URL.

#### 4. Database Connection Errors

**Symptoms:**
- "Connection refused" errors
- "Authentication failed" errors
- Slow queries or timeouts

**Diagnosis:**
```bash
# Test database connectivity
psql $DATABASE_URL -c "SELECT 1"

# Check connection pool
curl http://localhost:8000/health/database
```

**Solutions:**
- Verify `DATABASE_URL` is correct
- Check PostgreSQL is running: `systemctl status postgresql`
- Check firewall rules
- Increase connection pool size if utilization > 90%

#### 5. API Circuit Breakers Open

**Symptoms:**
- "Circuit breaker is open" errors
- API calls failing
- Health check shows API unhealthy

**Diagnosis:**
```bash
# Check circuit breaker states
curl http://localhost:8000/health/apis

# Check logs for API errors
grep "api_error" logs/polytrader.log
```

**Solutions:**
- Wait for circuit breaker timeout (60 seconds)
- Check Polymarket API status
- Verify API credentials are correct
- Check network connectivity

#### 6. High Memory Usage

**Symptoms:**
- OOM errors
- Slow performance
- System swapping

**Diagnosis:**
```bash
# Run memory profiler
python scripts/profile_memory.py

# Check cache sizes
curl http://localhost:8000/api/metrics | grep cache_size
```

**Solutions:**
- Reduce cache sizes in configuration
- Increase system RAM
- Restart application to clear caches
- Check for memory leaks in logs

#### 7. Slow Signal Generation

**Symptoms:**
- Trade planning takes > 10 seconds
- Timeouts in trading loop
- High CPU usage

**Diagnosis:**
```bash
# Check latency metrics
curl http://localhost:8000/api/metrics | grep latency

# Check logs for timing
grep "trade_planning_timing" logs/polytrader.log
```

**Solutions:**
- Increase ThreadPoolExecutor workers
- Reduce number of markets processed
- Optimize database queries
- Enable more aggressive caching

---

## Rollback Procedures

### Quick Rollback (Service Restart)

```bash
# Systemd
sudo systemctl stop polytrader-trading polytrader-api
sudo systemctl start polytrader-api polytrader-trading

# Docker
docker stop polytrader
docker start polytrader
```

### Code Rollback

```bash
# Checkout previous version
git checkout <previous-tag>

# Reinstall dependencies
pip install -e .

# Restart services
sudo systemctl restart polytrader-api polytrader-trading
```

### Database Rollback

```bash
# Rollback one migration
alembic downgrade -1

# Rollback to specific version
alembic downgrade <revision>

# Verify schema
python scripts/verify_data_completeness.py
```

### Emergency Stop

```bash
# Stop all trading immediately
# Set ENABLE_LIVE_TRADING=false in .env
echo "ENABLE_LIVE_TRADING=false" >> .env

# Restart services
sudo systemctl restart polytrader-trading

# Verify trading stopped
curl http://localhost:8000/api/settings | grep enable_live_trading
```

---

## Operational Procedures

### Daily Operations

**Morning Checklist:**
1. Check system health: `curl http://localhost:8000/health/`
2. Review overnight logs: `grep ERROR logs/polytrader.log`
3. Check PnL: `curl http://localhost:8000/api/performance/summary`
4. Verify agent status: `curl http://localhost:8000/api/agents/competition/status`

**Evening Checklist:**
1. Review daily performance
2. Check for any alerts
3. Verify backups completed
4. Review error logs

### Weekly Operations

1. **Database Maintenance:**
   ```bash
   # Vacuum and analyze
   psql $DATABASE_URL -c "VACUUM ANALYZE;"
   
   # Check database size
   psql $DATABASE_URL -c "SELECT pg_size_pretty(pg_database_size('polytrader'));"
   ```

2. **Log Rotation:**
   ```bash
   # Rotate logs (if not using logrotate)
   cd logs
   gzip polytrader.log
   mv polytrader.log.gz polytrader-$(date +%Y%m%d).log.gz
   ```

3. **Performance Review:**
   - Review latency metrics
   - Check for degradation trends
   - Optimize slow queries

### Monthly Operations

1. **Dependency Updates:**
   ```bash
   # Check for updates
   pip list --outdated
   
   # Update dependencies (test first!)
   pip install --upgrade <package>
   ```

2. **Security Audit:**
   - Review access logs
   - Rotate API keys
   - Update SSL certificates

3. **Capacity Planning:**
   - Review growth trends
   - Plan for scaling needs
   - Optimize resource usage

### Backup Procedures

**Database Backup:**
```bash
# Daily backup
pg_dump $DATABASE_URL | gzip > backups/polytrader-$(date +%Y%m%d).sql.gz

# Verify backup
gunzip -c backups/polytrader-$(date +%Y%m%d).sql.gz | head -n 20
```

**Configuration Backup:**
```bash
# Backup configuration
tar -czf backups/config-$(date +%Y%m%d).tar.gz .env pyproject.toml
```

**Restore Procedure:**
```bash
# Restore database
gunzip -c backups/polytrader-20260120.sql.gz | psql $DATABASE_URL

# Restore configuration
tar -xzf backups/config-20260120.tar.gz
```

---

## Emergency Contacts

**On-Call Engineer:** [Your contact info]  
**Database Admin:** [DBA contact info]  
**Infrastructure Team:** [Team contact info]

**Escalation Path:**
1. On-call engineer (immediate)
2. Team lead (15 minutes)
3. CTO (30 minutes)

---

## Appendix

### Useful Commands

```bash
# Check service status
sudo systemctl status polytrader-api polytrader-trading

# View logs in real-time
tail -f logs/polytrader.log

# Check database connections
psql $DATABASE_URL -c "SELECT count(*) FROM pg_stat_activity WHERE datname='polytrader';"

# Check memory usage
ps aux | grep python

# Check disk usage
df -h

# Check network connectivity
curl -I https://clob.polymarket.com
```

### Configuration Reference

See `docs/ENVIRONMENT_VARIABLES.md` for complete environment variable reference.

### Architecture Reference

See `docs/ARCHITECTURE.md` for system architecture details.

### Insider detection service (3rd party dependencies)

The **insider-detection** service (NewTraderDetector, FreshWalletSignalConverter, InsiderSignalStrategy cache) depends on external services as follows:

- **Trade source (required for detection):** At least one of **Subgraph** (Goldsky or The Graph) for polling, or **Alchemy** (or other Polygon WebSocket via `POLYGON_WSS_URL`) for realtime. Without both, the service cannot fetch on-chain order-fill data. Subgraph is the canonical fallback when Alchemy is unavailable or rate-limited.
- **Polymarket Data API (optional for detection):** Used for profiling new traders (positions, PnL, “worth tracking”). If Data API is disabled or unavailable, detection and `fresh_wallet_alerts` still run; profiling and adding traders to whale tracking do not.
- **Alchemy (optional):** Enables realtime mode (~&lt;500ms latency). If `ALCHEMY_API_KEY` / `POLYGON_WSS_URL` are not set or Alchemy returns 429, the pipeline falls back to polling (subgraph); detection still runs with ~5 min latency.

**Operational note:** Disabling Data API or Alchemy only reduces functionality (no profiling or no realtime). Detection can still run on subgraph-only polling. See [docs/audit/F1_INSIDER_DETECTION_3RD_PARTY_AUDIT.md](audit/F1_INSIDER_DETECTION_3RD_PARTY_AUDIT.md) for full audit and alternatives.

---

**Document Version**: 1.0  
**Last Updated**: 2026-01-20  
**Next Review**: 2026-04-20
