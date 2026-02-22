# Agent 1 — Data Flows and Database Report

**Audit:** Railway 3rd Party Audit  
**Agent:** Data & DB audit agent  
**Date:** 2026-02-22  
**Plan reference:** docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md §3 Agent 1

---

## 1. Data-collection entrypoint (Input 12)

**Status: Resolved (already fixed in repo).**

The audit plan noted that `railway.toml` might reference non-existent `scripts/core/start/start_data_collection.py`. The current configuration is correct:

- **data-collection** service uses `startCommand = "bash deployment/railway/start-data-collection.sh"`.
- That script runs bootstrap, migrations, then `scripts/core/start/start_unified_collection.py` with tiered orderbook and OHLCV limits (see [deployment/railway/start-data-collection.sh](deployment/railway/start-data-collection.sh)).
- Comments in railway.toml (lines 475–478) document that `start_data_collection.py` does not exist and the canonical entry is `start_unified_collection.py` via the shell script.

No code change required. If any other doc or dashboard still references `start_data_collection.py`, it should be updated to the script or to `start_unified_collection.py` for consistency.

---

## 2. Data flow diagram

### 2.1 High-level flow

```mermaid
flowchart LR
  subgraph ingestion [Ingestion]
    DataCollection[data-collection]
    OrderbookColl[orderbook-collection]
  end
  subgraph storage [Storage]
    PG[(PostgreSQL/TimescaleDB)]
  end
  subgraph consumption [Consumption]
    FactorCalc[factor-calculation]
    PaperTrading[paper-trading]
    Signals[signals]
  end
  Gamma[Gamma API]
  CLOB[CLOB API]
  DataAPI[Data API]
  Gamma --> DataCollection
  CLOB --> DataCollection
  DataAPI --> DataCollection
  CLOB --> OrderbookColl
  DataCollection --> PG
  OrderbookColl --> PG
  PG --> FactorCalc
  PG --> PaperTrading
  PG --> Signals
```

### 2.2 Services and main tables

| Service | Reads | Writes | Notes |
|--------|--------|--------|--------|
| **data-collection** | markets, outcomes (for active list) | markets, outcomes, ohlcv_bars, orderbook_snapshots (tiered) | Entry: start-data-collection.sh → start_unified_collection.py |
| **orderbook-collection** | markets/outcomes (for snapshot list) | orderbook_snapshots | Snapshot mode; start_orderbook_collection.py |
| **factor-calculation** | markets, ohlcv_bars, orderbook, trader/whale tables | market_factor_scores, factor-related | FactorCalculationService; tiered (tier1/tier2/aggregate) |
| **paper-trading** | markets, outcomes, ohlcv_bars, orderbook_snapshots, signals, market_factor_scores, positions, orders, agent_deployment_state | signals, orders, positions, trades, agent_deployment_state, heartbeats | TradingOrchestrator; MarketDiscoveryService writes markets/outcomes |
| **signals** (in API / paper-trading) | markets, ohlcv_bars, orderbook_snapshots, market_factor_scores | signals | SignalEngine, signal_collector; consume factor cache |

### 2.3 Key tables (schema/performance)

- **Core:** markets, outcomes, ohlcv_bars, orderbook_snapshots, trades, signals  
- **Factors:** market_factor_scores, factor validation/analysis tables  
- **Whale:** whale position snapshots, whale_derived_trades, whale_activity_tiers  
- **Agent/ops:** agent_deployment_state, kill_switch, idempotency_keys, strategy_state  

Repositories live under `src/polytrader/data/storage/repositories/`; ingestion under `src/polytrader/data/ingestion/` (market_discovery, orderbook_streaming, pipeline_monitor) and `src/polytrader/data/polymarket/` (websocket_client).

---

## 3. Log-derived issues (root-cause summary)

### 3.1 Stale subscriptions (subscription_health_check, 96%+ stale_percentage)

- **Location:** `data.ingestion.pipeline_monitor` — `HeartbeatMonitor` and health-check loop.
- **Mechanism:** Each WebSocket price subscription is tracked with `SubscriptionHeartbeat`. If no message is received within `stale_threshold_seconds` (default 60), the subscription is considered stale. The monitor logs `subscription_health_check` with `stale_count`, `stale_percentage`, `healthy_count`.
- **Root cause:** 96%+ stale means most subscriptions are not receiving price updates. This is consistent with: (1) **websocket_connection_closed** and frequent reconnects (connection drops before bars can be flushed); (2) too many subscriptions per connection (e.g. uncapped OHLCV limit) causing server-side closure or rate limits; (3) ID mismatch (subscribing with DB outcome id instead of CLOB token id) so no updates received. See [OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md](docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md).
- **Recommendation:** Keep OHLCV/orderbook limits capped in production (e.g. start-data-collection.sh already uses tiered limits). Ensure WebSocket uses CLOB token IDs for subscriptions and that reconnection/resubscription does not flood the server. Pipeline monitor is correctly surfacing the symptom; fix the collection path (connection stability, subscription count, ID usage).

### 3.2 Factor staleness (low_factor_coverage, fresh_pct=0.0)

- **Location:** `analytics.factors.factor_calculation_service` — `_check_factor_health()`.
- **Mechanism:** Health check queries `market_factor_scores`: `fresh` = rows with `score_date > NOW() - INTERVAL '2 hours'`. If `fresh_pct < 0.8`, it logs `low_factor_coverage` with fresh_count, total_count, threshold.
- **Root cause:** fresh_pct=0.0 means no rows in `market_factor_scores` have score_date in the last 2 hours. Possible causes: (1) FactorCalculationService not running or crashing before write; (2) no markets to compute (e.g. dependency on data-collection or market discovery); (3) DB errors or long-running queries blocking writes; (4) clock/timezone issues on score_date.
- **Recommendation:** Verify factor-calculation service is running and that it receives a non-empty market list (e.g. from markets table populated by data-collection or discovery). Check logs for `factor_calculation_service_started`, `factor_health_check_no_data`, and any DB errors. Agent 2 (signals) can tie low_factor_coverage to signal quality and fallback to on-demand calculation.

### 3.3 websocket_connection_closed

- **Location:** `data.polymarket.websocket_client`.
- **Mechanism:** Logged when the WebSocket connection closes (server or client side). Reconnect logic uses exponential backoff; on reconnect, subscriptions are re-sent. With very large subscription counts (e.g. 31k), the connection often closes before meaningful data flows (see [OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md](docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md)).
- **Root cause:** Too many subscriptions per connection and/or ID mismatch (DB id vs CLOB token id) leading to no or few updates; connection may be closed by server or idle timeout.
- **Recommendation:** Use capped OHLCV limits (e.g. 200–500 markets) in production; ensure subscription and save_bars use CLOB token IDs where required. See [IMPLEMENTATION_PLAN_RAILWAY_FIX.md](docs/IMPLEMENTATION_PLAN_RAILWAY_FIX.md) and OHLCV root cause doc.

### 3.4 Postgres "Connection reset by peer"

- **Location:** DB server (observed in production logs).
- **Mechanism:** Client connection is closed by the server or network; often due to idle timeout, pool exhaustion, or network drops.
- **Code/config:** `scripts/start_paper_trading_with_monitoring.py` sets `DB_SYNC_POOL_SIZE=5`, `DB_SYNC_MAX_OVERFLOW=10`, `DB_ASYNC_POOL_SIZE=5`, `DB_ASYNC_MAX_OVERFLOW=10` before importing DB. The engine is created in `src/polytrader/data/storage/database.py` (pool_recycle documented there). [POSTGRESQL_SETUP.md](docs/POSTGRESQL_SETUP.md) documents pool_size=20, max_overflow=40 as generic guidance; actual code uses env vars when set.
- **Recommendation:** (1) Confirm `data.storage.database` reads `DB_SYNC_POOL_SIZE` / `DB_SYNC_MAX_OVERFLOW` and uses `pool_pre_ping=True` and sensible `pool_recycle` (e.g. &lt; Railway/Postgres idle timeout). (2) Use internal URL `postgres.railway.internal:5432` from services. (3) Avoid long-lived transactions and ensure sessions are closed. (4) If resets persist, consider slightly larger pool or PgBouncer for connection pooling. Agent 6 report also recommends connection health checks and backoff on reset.

### 3.5 market_discovery timeout (task exceeded 300s, cancelled)

- **Location:** `orchestration.scheduler` (timeout wrapper) and `orchestration.scheduled_tasks.market_tasks` — `discover_markets()` runs `MarketDiscoveryService.discover_markets()` via `asyncio.to_thread`.
- **Mechanism:** Trading loop registers market_discovery with `timeout_seconds=300`. If discovery (Gamma/CLOB + DB) exceeds 300s, `asyncio.TimeoutError` is raised and the task is cancelled; logs show `scheduled_task_timeout` with task_id=market_discovery.
- **Root cause:** Discovery is I/O-heavy (many markets/outcomes, API pagination, DB writes). Cold cache or large dataset can exceed 300s. Documented in trading_loop.py (comments around 640–643).
- **Recommendation:** (a) Increase timeout for discovery-only runs (e.g. 600s) if acceptable; (b) make discovery incremental/smaller batches so no single run exceeds 300s; (c) warm cache at startup with one discovery run (longer timeout); (d) add metrics for discovery duration and log when &gt;200s. See Agent 6 performance report for bottleneck details.

---

## 4. Migration report

### 4.1 Inventory and ordering

- **Total:** 85 SQL files in `migrations/` (000 + 001–074).
- **Sort order (run-migrations.py):** By numeric prefix, then letter suffix, then full stem. Example: 006, 006b, 025, 025_add_alternative_data_tables_sqlite, 025c, 026, 026_add_cross_platform_tables_pg, 026_add_cross_platform_tables_sqlite, 026d. So duplicate numbers (025, 026) get a deterministic order by full filename.

### 4.2 Skip logic (run-migrations.py)

- **SQLite:** Skipped if filename contains `sqlite` or content contains `randomblob`, or `autoincrement` without `serial`.
- **TimescaleDB:** Skipped if content contains `create_hypertable` and the file does **not** contain exception handling (`exception` and `when undefined_function` or `when others`). So 004_timescaledb_hypertables.sql is skipped on Railway when TimescaleDB is not installed (no EXCEPTION block in that file).
- **Tracking:** Applied/skipped recorded in `_migrations` (filename, status).

### 4.3 Duplicates and variants

| Group | Files | Notes |
|-------|--------|--------|
| **040** | 040_insider_detection_v2.sql, 040_insider_detection_v2_no_timescale.sql | Same logical migration; no-TimescaleDB variant for Railway. Only one should apply per environment (TimescaleDB vs plain Postgres). |
| **025** | 025_add_alternative_data_tables.sql, 025_add_alternative_data_tables_sqlite.sql | Platform-specific; Railway runs PostgreSQL, so sqlite variant is skipped by filename. |
| **026** | 026_add_cross_platform_tables.sql, 026_add_cross_platform_tables_pg.sql, 026_add_cross_platform_tables_sqlite.sql | Platform-specific; run-migrations will run 026 and 026_pg (and skip 026_sqlite). Risk: 026 and 026_pg might both run — verify idempotency or that only one is needed on Postgres. |

### 4.4 Recommended migration list

- **Add (if missing from schema):** Indexes identified in schema/query findings below (e.g. keyset pagination 068 is already present; add any further indexes for factor_calculation_service or market discovery hot paths if not already covered).
- **Remove/archive:** None required immediately. Optionally archive or clearly document SQLite-only files (025_sqlite, 026_sqlite) so Railway operators don’t expect them to run.
- **Consolidate (optional):** For Railway, document that 040_no_timescale is the correct variant when TimescaleDB is not installed; 040 (with hypertables) when it is. No code change if both are present and skip logic prevents double application of conflicting DDL.
- **Ordering:** No change. run-migrations sort is deterministic; ensure new migrations use next number (e.g. 075_…) or timestamp-based convention per migrations/README.md.

---

## 5. Schema / query findings and pool sizing

### 5.1 Key tables and indexes (from migrations and docs)

- **Time-series:** orderbook_snapshots, ohlcv_bars, trades, signals — BRIN on timestamp, composite (market_id, outcome_id, timestamp), covering indexes where specified in [DATABASE_PERFORMANCE.md](docs/DATABASE_PERFORMANCE.md) and migrations 003, 005, 010.
- **Factors:** market_factor_scores — health check filters on score_date; ensure index on (score_date) or (market_id, score_date) for the 2-hour freshness query.
- **Markets:** markets — discovery and active-market queries use volume_24h, liquidity, status; 062_add_markets_status_index, 068_add_keyset_pagination_index (market ID loading) support performance.
- **Heavy tables:** orderbook_snapshots, ohlcv_bars, trades — expect large row counts; TimescaleDB (004) when available gives partitioning and compression. Migration 004 is skipped on Railway if TimescaleDB is not installed.

### 5.2 Hot paths and N+1

- **Factor calculation service:** Reads markets, then per-market or batched factor computation and writes to market_factor_scores. Batch writes and single health-check query (COUNT, MIN/MAX score_date) are appropriate; no N+1 identified in the health check.
- **Market discovery:** Writes markets/outcomes; can be heavy if many pages from Gamma/CLOB. Keyset pagination (068) reduces market ID loading time (noted in migration: 200–300s → &lt;30s on 61k+ markets).
- **Signal loading:** Repositories under data/storage/repositories (e.g. OrderbookSnapshotRepository, OHLCVBarRepository) — ensure list queries use indexed columns (market_id, outcome_id, timeframe, timestamp) and LIMITs to avoid full scans.

### 5.3 Connection pool sizing

- **Set today:** Paper trading script sets `DB_SYNC_POOL_SIZE=5`, `DB_SYNC_MAX_OVERFLOW=10`, `DB_ASYNC_*` same. Other services do not set these in the codebase; they use defaults from `data.storage.database` (likely default pool size if env unset).
- **Doc:** [POSTGRESQL_SETUP.md](docs/POSTGRESQL_SETUP.md) recommends pool_size=20, max_overflow=40 for high-frequency writes.
- **Recommendation:** Document in one place (e.g. POSTGRESQL_SETUP or deployment runbook) that Railway services should set `DB_SYNC_POOL_SIZE` and `DB_ASYNC_POOL_SIZE` per service (e.g. 5–10 for workers, 10–20 for API if needed). Use `pool_pre_ping=True` and `pool_recycle` &lt; DB/server idle timeout to reduce "Connection reset by peer". Ensure total connections across services stay under Postgres/Railway limit.

### 5.4 Recommended migrations to add (short list)

- **market_factor_scores:** Migration 016 already adds `idx_market_factor_scores_score_date` on `(score_date DESC)` and `idx_market_factor_scores_market_date` on `(market_id, score_date DESC)`; 067 adds further factor columns and indexes. No new index needed for the 2-hour freshness health check.
- **Optional:** Composite index for discovery/active-markets query (e.g. status, volume_24h DESC) if not already covered by 062/068.
- No removal recommended; archive list is optional (SQLite-only files).

---

## 6. Deliverables checklist

| Deliverable | Status |
|-------------|--------|
| Data flow diagram | Done (§2) |
| Data-collection entrypoint | Resolved (§1) |
| Migration report (ordering, duplicates, skip logic, add/remove list) | Done (§4) |
| Schema/query findings (indexes, hot paths, pool sizing) | Done (§5) |
| Log-derived issues (root-cause summary) | Done (§3) |
| Recommended migration add/remove list | Done (§4.4, §5.4) |

---

## 8. Root-cause fixes (post-audit)

The following code changes were made to address log-derived issues and improve performance/compatibility on Railway.

### 8.1 Connection pool recycle (Postgres "Connection reset by peer")

- **File:** `src/polytrader/data/storage/database.py`
- **Change:** Pool recycle is now configurable via `DB_POOL_RECYCLE_SECONDS` (default **600** seconds). Previously hardcoded 1800s; Railway’s proxy can close idle connections in ~10–20 min, so recycling at 10 min reduces "Connection reset by peer".
- **Compatibility:** Existing deployments keep previous behaviour if they set `DB_POOL_RECYCLE_SECONDS=1800`; new defaults are Railway-friendly.

### 8.2 Market discovery timeout configurable

- **Files:** `src/polytrader/core/config.py`, `src/polytrader/orchestration/trading_loop.py`
- **Change:** Added `market_discovery_timeout_seconds` (default 300). Trading loop uses `self.settings.market_discovery_timeout_seconds` when registering the market_discovery task. On Railway, set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` (or higher) if `scheduled_task_timeout` for market_discovery continues to fire.
- **Compatibility:** Default 300 preserves current behaviour; no config change required unless timeouts persist.

### 8.3 Factor service: no-markets warning

- **File:** `src/polytrader/analytics/factors/factor_calculation_service.py`
- **Change:** When tier1 or tier2 gets zero markets from `_get_top_markets` / `_get_all_active_markets`, the service now logs `factor_calculation_no_markets` with `tier` and a message to ensure data-collection or market discovery has run. This makes root cause of `low_factor_coverage` (fresh_pct=0.0) easier to diagnose.
- **Compatibility:** Logging only; no behaviour change.

### 8.4 OHLCV/WebSocket path (verified)

- **Verified (no code change):** `start_unified_collection.py` passes `(market_id, clob_token_id)` to `RealtimeIngestionService.start()` (subscription_list); Railway path uses `start-data-collection.sh` with `--ohlcv-limit 500` so limits are capped. CLOB token IDs are used for subscriptions and save_bars batch-resolves by id/clob_token_id. See [OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md](docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md).

### 8.5 Documentation

- **File:** `docs/POSTGRESQL_SETUP.md` — Connection pooling section updated to document `DB_SYNC_POOL_SIZE`, `DB_ASYNC_*`, and `DB_POOL_RECYCLE_SECONDS` with defaults and Railway recommendation.

---

## 9. Handoff

- **Agent 2 (Signals):** Factor coverage (low_factor_coverage) and factor_enrichment_failed; signal path and cache.
- **Agent 5 (Cleanups):** Config/script consistency (data-collection already correct); migration cleanup list in §4.
- **Agent 6 (Performance):** market_discovery timeout, Postgres connection resets, latency targets — see [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md). Operators can set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` and `DB_POOL_RECYCLE_SECONDS=600` on Railway as needed.
