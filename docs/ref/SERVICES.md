# Service Registry

Source of truth: [`railway.toml`](../../railway.toml). If this file conflicts with railway.toml, **railway.toml wins**.

---

## api

- **Railway name**: `api`
- **Purpose**: FastAPI REST backend for frontend and external integrations
- **RAM / CPU**: 3GB / 0.5 vCPU (3GB needed for ML library imports during strategy registration)
- **Start command**: `bash deployment/railway/start-api.sh`
- **Health check**: `/health/live` (120s timeout)
- **Health endpoints**: `/health/live`, `/health/`, `/health/cache`, `/health/database`
- **Health implementation**: `src/polytrader/api/routes/health.py`
- **watchPatterns**: `api/**`, `core/**`, Dockerfile, requirements.txt, pyproject.toml
- **Depends on**: PostgreSQL, Redis (optional)
- **How to verify**: `curl https://<api-url>/health/live`

---

## paper-trading

> **WARNING**: This service is called `paper-trading`, NOT "trading-loop". Old docs may use the wrong name.

- **Railway name**: `paper-trading`
- **Purpose**: Trading orchestrator running all 11 agents in paper trading mode
- **RAM / CPU**: 2GB / 1 vCPU
- **Start command**: `python scripts/start_paper_trading_with_monitoring.py`
- **Health check**: **NONE** (worker service, no HTTP server)
- **watchPatterns**: `orchestration/**`, `signals/**`, `execution/**`, `risk/**`, `portfolio/**`, `core/config.py`
- **Depends on**: PostgreSQL, data-collection (for fresh data)
- **How to verify**: Check Railway logs — no HTTP endpoint to curl
- **Common issues**: OOM at 2GB limit. Set `POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false` if memory-constrained.
- **Key env vars**: `PAPER_TRADING=true`, `ENABLE_LIVE_TRADING=false`, `DATABASE_URL`

---

## data-collection

- **Railway name**: `data-collection`
- **Purpose**: Market data ingestion (OHLCV, orderbook, discovery) from Polymarket APIs
- **RAM / CPU**: 768MB / 1 vCPU (highest CPU usage: 2293 vCPU-min)
- **Start command**: `bash deployment/railway/start-data-collection.sh`
- **Health check**: `/health/live` on port **8001** (30s timeout)
- **Health endpoints** (port 8001): `/health`, `/health/live`, `/health/websocket`
- **Health port**: Configurable via `HEALTH_PORT` env var (default: 8001)
- **watchPatterns**: `data/**`, `scripts/core/start/start_unified_collection.py`
- **Note**: `start_data_collection.py` does NOT exist. The canonical entry is `start_unified_collection.py`.
- **Common issues**: WebSocket connection drops, rate limiting from Polymarket APIs

---

## polytrader-factors

- **Railway name**: `polytrader-factors`
- **Purpose**: Background factor pre-computation with tiered scheduling (Tier 1: top 100 every 15 min, Tier 2: all markets every 60 min)
- **RAM / CPU**: 1.5GB / 1 vCPU
- **Start command**: `bash deployment/railway/start-factors.sh`
- **Health check**: **NONE** (worker service)
- **watchPatterns**: `analytics/factors/**`, `analytics/factor_*.py`
- **Key env vars**: `FACTOR_TIER1_INTERVAL`, `FACTOR_TIER2_INTERVAL`, `FACTOR_TIER1_COUNT`

---

## orderbook-collection

- **Railway name**: `orderbook-collection`
- **Purpose**: Real-time orderbook snapshots via polling
- **RAM / CPU**: 384MB / 0.5 vCPU
- **Start command**: `python scripts/core/start/start_orderbook_collection.py --mode snapshot --interval 60 --limit 200`
- **Health check**: **NONE** (worker service)
- **Key env vars**: `ORDERBOOK_INTERVAL`, `ORDERBOOK_LIMIT`

---

## insider-detection

- **Railway name**: `insider-detection`
- **Purpose**: Fresh wallet detection & pattern analysis via Polygon WebSocket
- **RAM / CPU**: 768MB / 0.5 vCPU
- **Start command**: `python deployment/railway/run-insider-detection.py`
- **Health check**: **NONE** (worker service)
- **Key env vars**: `ALCHEMY_API_KEY` (for WebSocket mode), `PAPER_TRADING`

---

## polytrader-whales

- **Railway name**: `polytrader-whales`
- **Purpose**: Whale position tracking & flow metrics (positions every 15 min, flow metrics every 5 min, performance daily)
- **RAM / CPU**: 384MB / 0.25 vCPU
- **Start command**: `python deployment/railway/run-migrations.py && bash deployment/railway/start-whales.sh`
- **Health check**: **NONE** (worker service)

---

## whale-monitoring

- **Railway name**: `whale-monitoring`
- **Purpose**: Tiered whale position monitoring & trade derivation (Tier 1 HOT: 2 min, Tier 2 WARM: 5 min, Tier 3 COLD: 15 min)
- **RAM / CPU**: 384MB / 0.25 vCPU
- **Start command**: `bash deployment/railway/start-whale-monitoring.sh`
- **Health check**: **NONE** (worker service)
- **Key env vars**: `WHALE_TIER1_INTERVAL`, `WHALE_TIER2_INTERVAL`, `WHALE_TIER3_INTERVAL`

---

## polytrader-intelligence

- **Railway name**: `polytrader-intelligence`
- **Purpose**: Background analytics and intelligence gathering
- **RAM / CPU**: 384MB / 0.25 vCPU
- **Start command**: `python scripts/core/start/start_intelligence_service.py`
- **Health check**: **NONE** (worker service)

---

## backtest

- **Railway name**: `backtest`
- **Purpose**: Strategy research & optimization pipeline (all 43 strategies)
- **RAM / CPU**: 8GB / 4 vCPU (Pro plan required)
- **Start command**: `python scripts/research/run_research_railway.py`
- **Health check**: **NONE** (batch job)
- **Replicas**: `0` by default — scale up via Railway dashboard when needed
- **Restart policy**: `NEVER` (research should complete, not restart)
- **No watchPatterns**: Will NOT auto-redeploy on code changes (prevents losing hours of progress)
- **Runtime**: ~8-15 hours for all strategies, ~1-2 hours per agent
- **Key env vars**: `RESEARCH_STRATEGIES`, `RESEARCH_START_DATE`, `RESEARCH_END_DATE`, `RESEARCH_CAPITAL`, `RESEARCH_RUN_ID`

---

## backup-daily

- **Railway name**: `backup-daily`
- **Purpose**: Automated daily database backup
- **Start command**: `bash scripts/backup/scheduled_backup.sh daily`
- **Schedule**: Cron `0 2 * * *` (02:00 UTC daily)
- **Restart policy**: `NEVER`

---

## backup-weekly

- **Railway name**: `backup-weekly`
- **Purpose**: Automated weekly database backup (longer retention)
- **Start command**: `bash scripts/backup/scheduled_backup.sh weekly`
- **Schedule**: Cron `0 3 * * 0` (03:00 UTC Sundays)
- **Restart policy**: `NEVER`
