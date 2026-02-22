# Railway Audit — Focused Agent Prompts

Short prompts for **6 focused audit agents** that drill into: Insiders (3rd party), Factors, Intelligence, Orderbook, Redis, and Retention.

**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §4b — scope and deliverables for each focused agent. **Where to add your info and short rules:** [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md).

**Common context (paste for every focused agent):**

- Read **CLAUDE.md** (project rules). Read **ARCHITECTURE.md** (design).
- Audit plan: **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** — §2.6 log-derived issues, §4b focused agents table.
- Before implementing fixes: check and update **docs/audit/MASTER_ISSUE_LIST.md**; claim the issue and run the test suite per **docs/audit/AUDIT_FIX_WORKFLOW.md**.
- Railway: API `https://polytrader-production-f895.up.railway.app`, Redis `crossover.proxy.rlwy.net`, Postgres internal for services.

---

## F1 — Insiders: 3rd party services and why we need one

**Role:** Insider detection & external dependencies audit.

**Prompt:**

You are auditing **insider detection** to answer: (1) What 3rd party services do we use for it? (2) Do we need a 3rd party service, and why?

**Do this:**
1. Trace data sources used by the insider pipeline: `scripts/agents/run_insider_detection_pipeline.py`, `deployment/railway/run-insider-detection.py`, `NewTraderDetector`, `FreshWalletSignalConverter`, `InsiderSignalStrategy`. Identify every external dependency (APIs, WebSockets, subgraphs).
2. Use **docs/EXTERNAL_SERVICES.md** for Polymarket CLOB, Gamma, Data API, subgraph (Goldsky), and any Polygon/Alchemy usage. Check `new_trader_detector.py` for polling (subgraph/API) vs realtime (Polygon event_subscriber, POLYGON_WSS_URL, Alchemy rate limits).
3. Answer: What 3rd party services are **required** today? What is **optional** (e.g. realtime vs polling)? What would we lose if we removed or replaced each? Are there alternatives (e.g. Data API only vs subgraph vs Polygon)?
4. Produce: List of 3rd party services used by insider detection with purpose and required/optional; recommendation on “do we need one” and why; alternatives and tradeoffs.

**Links:** [EXTERNAL_SERVICES.md](../EXTERNAL_SERVICES.md), [reports/INSIDER_DETECTION_RAILWAY_VALIDATION.md](../../reports/INSIDER_DETECTION_RAILWAY_VALIDATION.md), [docs/fixes/INSIDER_DETECTION_FIX_SUMMARY.md](../fixes/INSIDER_DETECTION_FIX_SUMMARY.md). Repo: `src/polytrader/analytics/new_trader_detector.py`, `data/polygon/event_subscriber.py`, `data/polymarket/subgraph_client.py`, `scripts/agents/run_insider_detection_pipeline.py`.

---

## F2 — Factors: current issues with factor generation

**Role:** Factor pipeline audit.

**Prompt:**

You are auditing **factor generation** to identify current issues and root causes (especially staleness and service health).

**Do this:**
1. Use **docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md** §2.6: chase **low_factor_coverage** (fresh_pct=0.0), and **factor_enrichment_failed** (MarketFactorScoreModel not bound to Session) in signal_engine. Link factor-calculation service health to signal quality.
2. Repo: `src/polytrader/analytics/factors/factor_calculation_service.py` (tiered jobs: tier1 15 min, tier2 60 min, aggregate hourly), `factor_calculator.py`, `FactorCalculator`, tables used for precomputed factors. Check dependency on data-collection (OHLCV, orderbook) and DB.
3. Identify: Why might fresh_pct be 0%? (scheduler not running, DB empty, tier1/tier2 failing, signal_engine reading stale or wrong table?) Session-bound model issue: where is MarketFactorScoreModel loaded and where is the session closed or not passed?
4. Produce: Current issues list with root causes; dependency diagram (data-collection → factor-calculation → paper-trading/signal_engine); recommendations (fixes, monitoring, logging).

**Links:** [RAILWAY_AGENT_2_SIGNAL_REPORT.md](RAILWAY_AGENT_2_SIGNAL_REPORT.md), [AGENT_1_DATA_DB_REPORT.md](AGENT_1_DATA_DB_REPORT.md). Repo: `analytics/factors/factor_calculation_service.py`, `analytics/factors/factor_calculator.py`, `signals/polymarket/signal_engine.py`, `scripts/core/start/start_factor_calculation_service.py`.

---

## F3 — Polytrader intelligence: current issues

**Role:** Intelligence service audit.

**Prompt:**

You are auditing the **Polytrader intelligence service** to identify current issues, failures, and gaps.

**Do this:**
1. Use **docs/INTELLIGENCE_SERVICE.md** and **docs/INTELLIGENCE_API.md** for architecture (Orchestrator, Discovery, Collector, Analyzer, Cache, Agent API). Entry: `scripts/core/start/start_intelligence_service.py` → `IntelligenceOrchestrator`. Railway service: `polytrader-intelligence` in railway.toml.
2. Repo: `src/polytrader/data/intelligence/` (orchestrator, discovery, collector, analyzer), `api/routes/intelligence.py`. Check logs and plan §2.6 for any intelligence-related errors (e.g. discovery timeouts, cache, API failures).
3. Identify: What fails in production? What do agents/strategies expect from the intelligence API vs what is actually provided? Gaps in data freshness, market coverage, or alerting.
4. Produce: Current issues list; component health (discovery, collector, analyzer, cache); recommendations (fixes, observability, API contracts).

**Links:** [INTELLIGENCE_SERVICE.md](../INTELLIGENCE_SERVICE.md), [INTELLIGENCE_API.md](../INTELLIGENCE_API.md), [ORDERBOOK_INTELLIGENCE_INTEGRATION.md](../ORDERBOOK_INTELLIGENCE_INTEGRATION.md). Repo: `data/intelligence/`, `api/routes/intelligence.py`, `scripts/core/start/start_intelligence_service.py`, `railway.toml`.

---

## F4 — Orderbook data: are we getting the right data?

**Role:** Orderbook data quality and consumer audit.

**Prompt:**

You are auditing **orderbook data** to answer: Are we collecting and serving the right data for strategies, Kelly, and ML?

**Do this:**
1. Use **docs/ORDERBOOK_COLLECTION_GUIDE.md** for modes (snapshot, streaming, full). Railway: `orderbook-collection` service (e.g. snapshot 60s, limit 200 from railway.toml). Entry: `scripts/core/start/start_orderbook_collection.py` and/or `OrderbookIngestionService`, `OrderbookStreamingService`.
2. Repo: `data/ingestion/orderbook_ingestion.py`, `data/ingestion/orderbook_streaming.py`, storage/repositories for orderbook snapshots; consumers: `signals/polymarket/orderbook_analyzer.py`, `orderbook_proxy.py`, Kelly `orderbook_aware_sizer.py`, `liquidity_analyzer.py`, `ml/orderbook_features.py`, strategies using orderbook (orderflow, microstructure). Check schema (e.g. `orderbook_snapshots` table) and retention (migration 014: 1 year if TimescaleDB).
3. Answer: What do we store (fields, granularity, frequency)? What do strategies and execution need? Gaps (e.g. markets not covered, depth, history length). Is snapshot vs streaming choice correct for current use?
4. Produce: Data flow (collection → storage → consumers); gap analysis (right data? coverage? freshness); recommendations (schema, retention, collection settings).

**Links:** [ORDERBOOK_COLLECTION_GUIDE.md](../ORDERBOOK_COLLECTION_GUIDE.md), [ORDERBOOK_INTELLIGENCE_INTEGRATION.md](../ORDERBOOK_INTELLIGENCE_INTEGRATION.md), [PHASE2_ORDERBOOK_COLLECTION_OPTIMIZATION.md](../PHASE2_ORDERBOOK_COLLECTION_OPTIMIZATION.md). Repo: `data/ingestion/orderbook_*.py`, `signals/polymarket/orderbook_*.py`, `risk/polymarket/kelly/orderbook_aware_sizer.py`, `api/routes/orderbook.py`, `migrations/` (orderbook_snapshots).

---

## F5 — Redis: impact and which services use it in production

**Role:** Redis usage and production impact audit.

**Prompt:**

You are auditing **Redis** usage: impact on performance and cost, and which services actually use it in production.

**Do this:**
1. Use **docs/REDIS_DEPLOYMENT.md** for intended rollout (CACHE_TYPE=redis per service). Production Redis: `crossover.proxy.rlwy.net`. Config: `core/config.py` (cache_type, redis_host); selection in `core/cache.py` (`get_cache()`, RedisCache vs InMemoryCache fallback).
2. Identify **which Railway services** have `CACHE_TYPE=redis` (and REDISHOST) set in deployment vs docs. Then identify **which code paths** use the global cache: grep for `get_cache()`, `cache.get`, `cache.set` — key files: `signal_engine.py`, `market_context_service.py`, `api/routes/health.py` (cache health), `leader_election.py` (Redis for leader election, REDIS_URL). Differentiate: shared cache abstraction (get_cache) vs local TTLCache vs leader_election Redis.
3. Answer: Which production services use Redis today? What is cached (keys, TTLs)? What is the impact of Redis being down (fallback to in-memory per process)? Cost/memory savings from shared Redis vs in-memory per service.
4. Produce: Table of services × Redis usage (configured vs actual); list of components using get_cache() and what they cache; impact summary and recommendations (ensure critical services use Redis, monitor fallback, hit-rate goals).

**Links:** [REDIS_DEPLOYMENT.md](../REDIS_DEPLOYMENT.md), [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md) §2, [CACHE_VALIDATION.md](../../CACHE_VALIDATION.md). Repo: `core/cache.py`, `core/config.py`, `api/routes/health.py`, `signals/polymarket/signal_engine.py`, `analytics/context/market_context_service.py`, `orchestration/leader_election.py`, `railway.toml`.

---

## F6 — Retention policy: when tables hit 1M rows (30+ days away)

**Role:** Data retention and table growth audit.

**Prompt:**

You are auditing **data retention policy** for when key tables approach or exceed ~1M rows (e.g. 30+ days away). Answer: Is retention needed? What are the downsides and what should we consider?

**Do this:**
1. Use **migrations/014_add_retention_policies.sql**: retention is implemented only when **TimescaleDB** is present (add_retention_policy). Railway Postgres may not have TimescaleDB — so today retention may be **not active** on Railway. Policies defined: orderbook_snapshots 1 year, ohlcv_bars 2 years, trades 2 years.
2. Identify high-growth tables: `ohlcv_bars`, `orderbook_snapshots`, `trades`, `market_context`, and any other time-series or append-only tables. Estimate row growth (e.g. bars per day, snapshots per day) and when ~1M rows is reached. Check for existing application-level retention (e.g. `market_context_service.cleanup_old_records(90)`, `context_storage.cleanup_old_records`, trading_loop 90-day context cleanup).
3. Answer: **Is retention needed?** (storage, query perf, backup size, cost.) **Downsides:** losing history for backtest/audit/compliance; one-off mistakes (wrong interval). **Considerations:** TimescaleDB vs plain Postgres (014 only runs with TimescaleDB); archive-to-cold-storage vs delete; compliance/audit requirements; runbook for changing retention; 1M-row threshold vs time-based (e.g. keep 90 days).
4. Produce: Short report: (a) Need for retention (yes/no and why), (b) Downsides and risks, (c) Considerations (platform, compliance, runbook), (d) Recommendation (e.g. enable TimescaleDB retention on Railway, or implement application-level retention for key tables with a 90-day or 1M-row policy, and document).

**Links:** [migrations/014_add_retention_policies.sql](../../migrations/014_add_retention_policies.sql), [migrations/README.md](../../migrations/README.md), [POSTGRESQL_SETUP.md](../POSTGRESQL_SETUP.md). Repo: `migrations/014_add_retention_policies.sql`, `analytics/context/context_storage.py`, `analytics/context/market_context_service.py`, `orchestration/scheduled_tasks/market_tasks.py`, `orchestration/trading_loop.py` (context cleanup). Plan §4b F6 deliverable: retention need, alternatives, downsides, implementation considerations.

---

## Which focused agents to create

| Id | Name | Main question |
|----|------|----------------|
| F1 | Insiders | What 3rd party services do we need for insider detection and why? |
| F2 | Factors | What current issues do we face with factor generation? |
| F3 | Polytrader intelligence | What issues do we currently face? |
| F4 | Orderbook data | Are we getting the right data? |
| F5 | Redis | Impact of Redis; which services actually use it in production? |
| F6 | Retention policy | When tables hit 1M rows — is retention needed? Downsides and considerations? |

Give each focused agent the **Common context** above plus the **F1–F6 prompt** from this file. They can run in parallel with each other and with the main 6 agents; F2 and F5 benefit from having read the main Agent 2 and Agent 6 reports if available.
