# Polytrader Railway Infrastructure — 3rd Party Audit Plan

**Document type:** Audit plan and agent brief  
**Date:** 2026-02-22  
**Scope:** Railway deployment, data flows, signals, trading engine, logs, migrations, performance & cost  
**Goal:** Discover root causes of errors, track failures, and recommend improvements for performance, professionalism, and trading readiness.

---

## 1. Status quo summary

### 1.1 Git status (as of audit kickoff)

| Item | Status |
|------|--------|
| **Branch** | `main` (up to date with `origin/main`) |
| **Uncommitted** | `execution_service.py`, `signal_collector.py` modified; `scripts/test_websocket_filtering.py` untracked |
| **Recent focus** | IC service diagnosis, order execution validation, OI warnings fix, migration/health endpoints, IC initialization fix |

### 1.2 Railway deployment (from `railway.toml` and docs)

| Service | Purpose | Replicas | Start command | Notes |
|---------|---------|----------|----------------|-------|
| **api** | FastAPI backend, health `/health/live` | 1 | run-migrations + uvicorn :8080 | 3GB RAM, runs migrations on boot |
| **paper-trading** | Trading loop + reconciliation + staleness + kill switch | 1 | `start_paper_trading_with_monitoring.py` | 2GB RAM |
| **data-collection** | Market data ingestion | 1 | `scripts/core/start/start_data_collection.py` | **Risk:** that path may not exist (only `start_data_collection.sh` found in repo) |
| **factor-calculation** | Factor pre-computation (tiered) | 1 | run-migrations + factor service | 1.5GB |
| **orderbook-collection** | Orderbook snapshots | 1 | snapshot mode 60s, limit 200 | 384MB |
| **insider-detection** | Fresh wallet / pattern detection | 1 | `run-insider-detection.py` | 768MB |
| **polytrader-whales** | Whale positions + flow + discovery | 1 | run-migrations + start-whales.sh | 384MB |
| **whale-monitoring** | Tiered whale monitoring | 1 | start-whale-monitoring.sh | 384MB |
| **polytrader-intelligence** | Analytics / intelligence | 1 | start_intelligence_service.py | 384MB |
| **backup-daily / backup-weekly** | DB backups | 1 each | Cron (2 AM UTC daily, 3 AM Sun weekly) | NEVER restart |
| **backtest** | Research pipeline | 0 (off by default) | run_research_railway.py | 8GB, 4 vCPU when scaled up |

**Shared:** Redis (Railway-managed, e.g. `REDISHOST=redis-q233.railway.internal`), PostgreSQL (internal host).

### 1.3 Known issues (from existing docs and audit index)

- **Safety controls:** RAILWAY_VALIDATION_FINDINGS.md — safety controls use in-memory state and structured logs; no evidence in logs of initialization or use on Railway; DB access from local machine not possible (internal hostname).
- **Logs:** RAILWAY_LOG_ANALYSIS_RESULTS.md — no safety-related log keywords in data-collection or paper-trading; default `RAILWAY_LOG_LEVEL` drops INFO/DEBUG on Railway (rate limit 500 logs/sec).
- **Previous code audit:** `.cursor/audit/000_AUDIT_INDEX.md` — 8 component P0 + 17+ async/sync P0, plus P1/P2 in execution, risk, trading loop, Kelly, smart router, risk manager; session and type boundary issues.
- **Migrations:** 86 SQL files (000–074), mixed naming (numeric, letter suffixes); TimescaleDB optional with fallback; SQLite-specific and `_no_timescale` variants present.

---

## 2. Required inputs (links, URLs, access)

To run the audit, the following need to be provided to the audit team.

### 2.1 Railway and environment (provided)

| # | Input | Value | Used by |
|---|--------|--------|--------|
| 1 | **Railway project URL** | `https://railway.com/project/31ea39d8-9878-471a-9f56-327a6a199fc6?environmentId=1f25be9c-1cec-467d-a94c-b4d992836e86` | All |
| 2 | **Production API base URL** | `https://polytrader-production-f895.up.railway.app` (for `/health/*`, `/api/*`) | All |
| 3 | **Railway CLI access** | Ability to run `railway status`, `railway logs --service <name>`, `railway run ...` (or equivalent log/exec access) | Logs, perf, trading |
| 4 | **Environment list** | Production environment ID above; which services run there (see §1.2) | All |
| 5 | **Redis** | In use. Host: `crossover.proxy.rlwy.net` (production Redis) | Perf, cache |

### 2.1b Database URLs (provided)

| # | Input | Value | Used by |
|---|--------|--------|--------|
| 6a | **Postgres public URL** | `postgresql://postgres:***@metro.proxy.rlwy.net:54289/railway` | From outside Railway |
| 6b | **Postgres internal** | `postgresql://postgres:***@postgres.railway.internal:5432/railway` | From services inside Railway |

### 2.2 Database (read-only acceptable)
**Note:** Use internal URL only from within Railway network; public URL for local/audit DB access if allowed.

| # | Input | Description | Used by |
|---|--------|-------------|--------|
| 6 | **DB access from inside Railway** | Read-only DB connection from a service that can reach `postgres.railway.internal` (e.g. diagnostic endpoint, or `railway run` from a context that resolves internal host) | Data flows, DB, migrations |
| 7 | **List of applied migrations** | Contents of `_migrations` (or equivalent) table: `filename`, `status`, `applied_at` | Migrations, DB |
| 8 | **Schema dump (optional)** | `pg_dump --schema-only` or list of tables/indexes for key tables (markets, ohlcv_bars, orderbook_snapshots, signals, trades, agent_deployment_state, etc.) | DB, data flows |

### 2.3 Logs and observability

| # | Input | Description | Used by |
|---|--------|-------------|--------|
| 9 | **Log export (per service)** | Sample of recent logs (e.g. last 24–48h) for api, paper-trading, data-collection, factor-calculation, insider-detection (CSV/JSON or shared log viewer link) | Logs, signals, trading |
| 10 | **Log level configuration** | Per-service or global `RAILWAY_LOG_LEVEL` (DEBUG/INFO/WARNING) and any log sampling/filtering | Logs |
| 11 | **Grafana / metrics URL (if any)** | Dashboard or Prometheus endpoint for latency, errors, throughput | Perf, trading |

### 2.4 Code and config (in repo)

| # | Input | Description | Used by |
|---|--------|-------------|--------|
| 12 | **Resolved data-collection entrypoint** | Confirm whether production uses `scripts/core/start/start_data_collection.py` or another entry (e.g. `start_data_collection.sh` or different path); fix or document | Data flows, deployment |
| 13 | **Current P0/P1 fixes** | Which of the issues in `.cursor/audit/000_AUDIT_INDEX.md` are already fixed (so agents don’t re-audit fixed code) | All |

### 2.5 Checklist for audit sponsor

- [ ] Railway project and API base URL shared with audit team  
- [ ] Railway CLI or log export access for api, paper-trading, data-collection, factor-calculation, insider-detection  
- [ ] Read-only DB access from inside Railway network (or migration table + schema dump)  
- [ ] Confirmation of data-collection start command and that the referenced script exists or is corrected  
- [ ] List of P0/P1 items already fixed since last audit  
- [ ] (Optional) Redis in use and cache health endpoint available  
- [ ] (Optional) Grafana/metrics URL  

### 2.6 Recent log-derived issues (chase in audit)

These were observed in recent production logs; agents should trace root causes and include in findings.

| Issue | Log / component | Likely area | Agent |
|-------|------------------|-------------|--------|
| **SQLAlchemy session** | `factor_enrichment_failed`: "Instance &lt;MarketFactorScoreModel ...&gt; is not bound to a Session" | `signals.polymarket.signal_engine` | 2 (Signals) |
| **High signal latency** | `high_latency_detected`: operation=signal_generation_sync, latency 1.3s–2.3s | `core.latency_tracker` | 2, 6 (Signals, Perf) |
| **Stale subscriptions** | `subscription_health_check`: stale_percentage 96%+ (e.g. 1000/1040) | `data.ingestion.pipeline_monitor` | 1 (Data) |
| **Whale datetime** | `whale_demotion_check_failed`: "can't subtract offset-naive and offset-aware datetimes" | `analytics.factors.whale_monitoring_service` | 1, 5 (Data, Cleanup) |
| **market_discovery timeout** | Task exceeded 300s and was cancelled | `orchestration.scheduler` | 1, 6 (Data, Perf) |
| **PositionRepository** | `get_tail_positions_failed`: 'PositionRepository' object has no attribute 'list_open' | `orchestration.tail_position_monitor` | 3 (Trading) |
| **Factor staleness** | `low_factor_coverage`: fresh_pct=0.0 | `analytics.factors.factor_calculation_service` | 1, 2 (Data, Signals) |
| **Market ID format** | `invalid_market_id_format`: "Market ID must be numeric, not slug" | `execution.polymarket.resolution_monitor` | 3 (Trading) |
| **Resolution check** | `resolution_check_failed`: Market not found | `execution.polymarket.resolution_monitor` | 3 (Trading) |
| **WebSocket** | `websocket_connection_closed` | `data.polymarket.websocket_client` | 1 (Data) |
| **Postgres** | "could not receive data from client: Connection reset by peer" | DB server | 1, 6 (Data, Perf) |

---

## 3. Audit agents (5–6 agents)

The audit is split into **6 agents**. Each agent has a clear scope, deliverables, and dependency on the inputs above.

---

### Agent 1 — Data flows and database

**Owner:** Data & DB audit agent  
**Focus:** Data flows end-to-end, schema correctness, migration hygiene, and DB performance.

**Scope**

- Trace data flows: ingestion (data-collection, orderbook-collection) → storage (PostgreSQL/TimescaleDB) → consumption (factor-calculation, paper-trading, signals).
- Verify schema vs code: key tables (markets, outcomes, ohlcv_bars, orderbook_snapshots, signals, trades, agent_deployment_state, factor tables, whale tables) and indexes.
- Migrations: ordering, duplicates, SQLite-only or TimescaleDB-only files, `_no_timescale` vs main 040, idempotency, and run-migrations skip logic.
- DB performance: connection pooling (DB_SYNC_POOL_SIZE etc.), N+1 or missing indexes on hot paths, large table sizes.

**Inputs needed**

- 6, 7, 8 (DB access or migration list + schema dump)  
- 12 (data-collection entrypoint)  
- Repo: `migrations/`, `deployment/railway/run-migrations.py`, `src/polytrader/data/`, storage and repository layers.

**Deliverables**

- Data flow diagram (ingestion → DB → consumers).
- Migration report: ordering, duplicates, recommended cleanups (consolidate or remove obsolete).
- Schema/query findings: missing indexes, heavy tables, pool sizing.
- Short list of recommended migrations to add (e.g. indexes) or remove/archive.

---

### Agent 2 — Signal generation

**Owner:** Signal & strategy audit agent  
**Focus:** Signal pipeline correctness, latency, and integration with the trading engine.

**Scope**

- Signal path: from market/orderbook/factor data → strategy evaluation → signal output (e.g. unified signals, IC, arbitrage).
- Key files: `signal_engine.py`, `signal_collector.py`, `integrated_strategy_evaluator`, strategy registry, hot paths (e.g. `orchestration/hot_paths/signal_pipeline.py`, `realtime_arbitrage_detector`).
- Consistency: strategy registration, market filtering, caching (in-memory vs Redis), and dependency on factor-calculation and data-collection.
- Correctness: use of async/sync, session handling, and any P0/P1 from audit index that relate to signals.

**Inputs needed**

- 2, 9 (API base URL, logs for paper-trading and data-collection)  
- 13 (known P0/P1 fixes)  
- Repo: `src/polytrader/signals/`, `orchestration/hot_paths/`, strategy registration and evaluation.

**Deliverables**

- Signal pipeline diagram and main failure points.
- Findings: bugs, dead code, cache misuse, blocking calls on hot path.
- Recommendations: logging improvements, metrics, and cleanup.

---

### Agent 3 — Trading engine (execution and risk)

**Owner:** Trading engine audit agent  
**Focus:** Order path, risk checks, execution service, and paper vs live behavior.

**Scope**

- Order path: signal → risk (risk_enforcer, risk_manager, kelly, edge_calculator, smart_router) → execution (execution_service, paper_execution) → CLOB/position sync.
- Safety: kill switch, circuit breaker, rate limiter, position limits, compliance (from RAILWAY_VALIDATION_FINDINGS and code).
- Execution: execution_service.py, paper_execution, position_sync, reconciliation; validation thresholds and fail-open/fail-closed behavior.
- Consistency with audit index: P0/P1 in execution_service, risk_enforcer, risk_manager, kelly, smart_router; async/sync and session usage.

**Inputs needed**

- 2, 3, 9 (API, Railway CLI/logs for paper-trading)  
- 11 (metrics if available)  
- 13 (list of fixed P0/P1)  
- Repo: `execution/`, `risk/`, `safety/`, `orchestration/trading_loop.py`, `scripts/start_paper_trading_with_monitoring.py`.

**Deliverables**

- Order lifecycle diagram and where safety checks run.
- Findings: bugs, silent failures, incorrect validation, async/sync/session issues.
- Recommendation: diagnostic endpoint for safety status (e.g. `/api/safety/status`) and minimal logging to confirm safety checks in production.

---

### Agent 4 — Logs and log management

**Owner:** Observability & logs audit agent  
**Focus:** Log generation, structure, retention, and usefulness for debugging and compliance.

**Scope**

- Setup: `core/logging.py`, structlog configuration, Railway filter (filter_by_level, RAILWAY_LOG_LEVEL), and per-service defaults.
- Safety and trading: whether safety controls and trading decisions emit structured, searchable logs (e.g. safety_controls_initialized, signal_generated, order_submitted, trade_rejected).
- Volume and rate limiting: 500 logs/sec limit, drop of INFO/DEBUG by default, impact on debugging.
- Retention and search: Railway log retention, search/filter capabilities, and any export or forwarding.

**Inputs needed**

- 9, 10 (log samples, RAILWAY_LOG_LEVEL and any filtering)  
- Repo: `src/polytrader/core/logging.py`, `safety/audit_logger.py`, and key log call sites in execution, risk, orchestration.

**Deliverables**

- Log architecture summary (what is logged, where, at what level).
- Gap analysis: missing events (safety, signals, orders), over-logging, and rate-limit risk.
- Recommendations: minimal set of events to add, suggested levels per service, and retention/export if needed for compliance.

---

### Agent 5 — Cleanups (migrations, dead code, config)

**Owner:** Cleanup & hygiene audit agent  
**Focus:** Migrations, unused or duplicate code, and config consistency.

**Scope**

- Migrations: duplicate or obsolete files (e.g. 040 vs 040_insider_detection_v2_no_timescale), SQLite-only in a PostgreSQL-only Railway, ordering and naming (README convention: timestamp-based for new).
- Dead code: unused strategies, deprecated RegimeDetector copies (see audit index), unused routes or scripts.
- Config: railway.toml vs actual start commands, env vars (e.g. CACHE_TYPE, REDIS*, DATABASE_URL), and mismatches (e.g. start_data_collection.py path).
- Scripts: `scripts/` and `deployment/railway/` — which are used in production, which are dev-only or obsolete.

**Inputs needed**

- 7 (applied migrations list)  
- 12 (data-collection entrypoint)  
- Repo: `migrations/`, `railway.toml`, `scripts/`, `deployment/railway/`, and references to RegimeDetector / duplicate components.

**Deliverables**

- Migration cleanup list: keep, merge, archive, or remove.
- Dead/duplicate code list with file paths and suggested actions.
- Config and script audit: corrections for railway.toml and start commands.

---

### Agent 6 — Performance, cache, and cloud spend

**Owner:** Performance & cost audit agent  
**Focus:** Latency, throughput, cache usage, and Railway resource/cost optimization.

**Scope**

- Performance: ARCHITECTURE.md targets (e.g. arbitrage E2E P95 &lt; 500ms, trading loop cycle 10s, DB P95 &lt; 50ms); where to measure and current bottlenecks (DB, API, factor calculation, signal path).
- Cache: in-memory vs Redis (CACHE_TYPE, REDISHOST), hit rates, cache key design, and memory pressure (e.g. API 3GB for ML imports).
- Railway: resource allocation per service (CPU, memory), which services are always on vs cron; over-provisioning and right-sizing; backup and retention impact on cost.
- External: CLOB/Gamma latency and rate limits; impact on E2E.

**Inputs needed**

- 2, 3, 5 (API URL, Railway CLI, Redis/cache health)  
- 11 (Grafana/metrics if available)  
- Repo: `ARCHITECTURE.md`, `railway.toml`, `core/cache.py`, latency-sensitive paths in signals and execution.

**Deliverables**

- Performance summary vs targets and bottleneck list.
- Cache usage and recommendations (keys, TTLs, Redis vs in-memory per service).
- Railway cost/right-sizing table and recommendations (e.g. reduce replicas or resources for non-critical services, cron vs always-on).

---

## 4. Execution order and handoffs

| Phase | Agent(s) | Dependency | Output for others |
|-------|----------|-------------|-------------------|
| 1 | Agent 1 (Data/DB), Agent 5 (Cleanups) | Inputs 6–8, 12, 7 | Data flow diagram; migration and schema findings; cleanup list |
| 2 | Agent 4 (Logs) | Inputs 9, 10 | Log gap list; recommended events and levels |
| 3 | Agent 2 (Signals), Agent 3 (Trading) | Phase 1 outputs, Inputs 2, 9, 13 | Signal/trading findings; safety and execution issues |
| 4 | Agent 6 (Perf/cache) | Phase 2–3, Inputs 5, 11 | Perf vs targets; cache and cost recommendations |

- **Agent 1 and 5** can run in parallel once inputs are available.  
- **Agent 4** can run in parallel with Phase 1.  
- **Agent 2 and 3** should use Phase 1 outputs (and Agent 4’s log gaps) for full context.  
- **Agent 6** should run after Agents 2 and 3 so latency and bottlenecks are clear.

---

## 4b. Focused audit agents (additional)

These agents drill into specific areas. They can run in parallel with or after the main 6 agents; see **docs/audit/RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md** for prompts and links.

| # | Agent | Focus | Key question |
|---|--------|--------|----------------|
| **F1** | Insiders | 3rd party services for insider detection; do we need one and why? | What external services does insider detection use (subgraph, Polygon/Alchemy, etc.)? What do we need and what are the alternatives? |
| **F2** | Factors | Current issues with factor generation | low_factor_coverage (fresh_pct=0.0), factor_calculation_service tiering, staleness, dependency on data-collection. |
| **F3** | Polytrader intelligence | Current issues with the intelligence service | Orchestrator, discovery/collector/analyzer, cache, API; failures and gaps. |
| **F4** | Orderbook data | Are we getting the right data? | Snapshot vs streaming, schema, consumers (strategies, Kelly, ML), quality and coverage. |
| **F5** | Redis | Impact and which services use it in production | core/cache.py usage; which Railway services have CACHE_TYPE=redis; hit rates, fallback, cost. |
| **F6** | Retention policy | When tables hit 1M rows (30+ days away) | Is retention needed? Downsides and considerations; TimescaleDB vs plain Postgres; migration 014. |

**Deliverables (per focused agent):** Short report answering the key question(s), findings, and recommendations. **F6** deliverable: retention need/alternatives, downsides, and implementation considerations (e.g. 1M-row threshold, archive vs delete, compliance).

---

## 5. Consolidated deliverables (after all agents)

- **Executive summary:** Top 10 risks and top 5 improvements (with owners).  
- **Data & DB report:** Data flow diagram, migration report, schema/query recommendations.  
- **Signal report:** Pipeline diagram, findings, and recommendations.  
- **Trading engine report:** Order/safety diagram, findings, and safety visibility recommendation.  
- **Log report:** Log architecture, gaps, and recommendations.  
- **Cleanup report:** Migration and code cleanup list; config/script fixes.  
- **Performance & cost report:** Targets vs current, cache, and Railway right-sizing.  
- **Master Issue List:** Maintained at `docs/audit/MASTER_ISSUE_LIST.md`; all findings from all agents are merged and deduplicated there (see Consolidation and fix workflow below).

### 5.1 Consolidation and fix workflow

1. **After each agent report:** Run consolidation into the Master Issue List (extract findings, deduplicate by area + title/symptom, add new rows or update source; log in Consolidation log).  
2. **Implementers:** Follow the fix workflow: claim → implement → test → close. See **`docs/audit/AUDIT_FIX_WORKFLOW.md`** for steps, test-by-area defaults, and overlap avoidance.  
3. **Rule:** No merge to main for an audit fix without the corresponding Master Issue List row marked `done`, the prescribed (or area-default) test suite passing, and sponsor sign-off. See **`docs/audit/AGENT_AUDIT_CONTRIBUTION.md`** for where agents add their info and how the sponsor signs off.  
4. **After all agent contributions:** Run consolidation and cleanup (fix duplicate IDs, dedupe), then sign-off queue and prioritized backlog — see **`docs/audit/AUDIT_NEXT_STEPS.md`**.

---

## 6. References

- `CLAUDE.md` — project rules and decision authority  
- `ARCHITECTURE.md` — system design, latency/cache decisions  
- **`docs/audit/RAILWAY_AUDIT_AGENT_PROMPTS.md`** — short prompts and links for each of the 6 audit agents  
- **`docs/audit/RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md`** — prompts for focused agents (Insiders, Factors, Intelligence, Orderbook, Redis, Retention)  
- **`docs/audit/MASTER_ISSUE_LIST.md`** — single source of truth for audit issue status; **`docs/audit/AUDIT_FIX_WORKFLOW.md`** — fix workflow (claim → implement → test → close); **`docs/audit/AGENT_AUDIT_CONTRIBUTION.md`** — where agents add info, short prompt, sponsor sign-off  
- `.cursor/audit/000_AUDIT_INDEX.md` — existing P0/P1/P2 and cross-component issues  
- `docs/RAILWAY_DEPLOYMENT_STATUS.md` — deployment state  
- `docs/RAILWAY_VALIDATION_FINDINGS.md` — safety controls and DB access limits  
- `docs/RAILWAY_LOG_ANALYSIS_RESULTS.md` — log analysis and missing safety logs  
- `docs/deployment/RAILWAY_PERFORMANCE_TRACKING_GUIDE.md` — performance tracking  
- `migrations/README.md` — migration conventions  
- `railway.toml` — service definitions and start commands  
