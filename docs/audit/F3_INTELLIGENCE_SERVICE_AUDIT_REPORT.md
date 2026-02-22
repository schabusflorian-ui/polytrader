# F3 — Polytrader Intelligence Service Audit Report

**Focused agent:** F3 (Polytrader intelligence)  
**Date:** 2026-02-22  
**Scope:** Current issues, failures, and gaps in the Polytrader intelligence service.  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §4b, §2.6.

---

## 1. Architecture summary

- **Entry:** `scripts/core/start/start_intelligence_service.py` → `IntelligenceOrchestrator`.
- **Railway service:** `polytrader-intelligence` (384MB, 0.25 vCPU), start: `python scripts/core/start/start_intelligence_service.py`.
- **Components:** Discovery (market discovery) → Collector (OHLCV, orderbook, metadata) → Analyzer (quality scores, opportunities, persistence) → Cache (in-memory) → Agent API (used by signal engine and HTTP routes).
- **Data flow:** Orchestrator runs APScheduler jobs: discovery every 15 min, collection every 5 min, analysis every 60 min. Analyzer writes to DB and populates **process-local** `IntelligenceCache`. `IntelligenceAPI` (used by API routes and signal engine) reads cache-first, then DB.

---

## 2. Current issues list

### 2.1 API route awaits sync method (bug)

- **Where:** `api/routes/intelligence.py`: `get_market_intelligence(market_id)` and whale/insider endpoints call `await intel_api.get_market_intelligence(market_id)`.
- **Issue:** `IntelligenceAPI.get_market_intelligence()` in `data/intelligence/api.py` is **synchronous**. In Python, `await` on a non-coroutine (e.g. `MarketIntelligence` or `None`) raises `TypeError: object ... can't be used in 'await' statement`.
- **Impact:** Endpoints `/intelligence/continuous/market/{market_id}`, `/intelligence/markets/{market_id}/whale-activity`, `/intelligence/markets/{market_id}/insider-risk` can crash when the sync method returns.
- **Recommendation:** Use `run_in_executor` for the sync call in the route, or add an async wrapper in the data layer that delegates to the sync method off the event loop.

### 2.2 Cache not shared across services

- **Where:** `data/intelligence/cache.py`: `IntelligenceCache` is **in-memory only** (thread-safe dict, TTL 300s, max 5000 markets). No Redis backend.
- **Issue:** The **polytrader-intelligence** process is the only one that fills the cache (orchestrator → analyzer → cache). The **api** and **paper-trading** processes each create their own `IntelligenceAPI` with `get_intelligence_cache()`, so they get **separate, empty** in-memory caches. Signal engine (in paper-trading) and HTTP API (in api) therefore **always fall back to DB** for intelligence.
- **Impact:** No cache hit benefit for signal generation or API; possible extra DB load and slightly staler experience than the 5‑minute TTL intended by the design. Docs (INTELLIGENCE_SERVICE.md) claim “<50ms API response times” with “cache-first” — only true inside the intelligence service process.
- **Recommendation:** Either (a) use a shared cache (e.g. Redis) for intelligence so api and paper-trading can hit the same cache, or (b) document that only the intelligence service has a warm cache and others read from DB, and add a simple health/stats endpoint that the intelligence service exposes (e.g. for monitoring).

### 2.3 Discovery has no timeout (intelligence service)

- **Where:** `data/intelligence/orchestrator.py`: `discover_markets()` calls `IntelligenceDiscovery.discover_markets()`, which calls **sync** `MarketDiscoveryService.discover_markets(status="open", limit=1000, incremental=True)` with **no timeout**.
- **Issue:** If Polymarket/Gamma is slow or hangs, the discovery job can block the APScheduler thread for a long time. There is no `asyncio.wait_for` or equivalent; the call is synchronous inside the async job.
- **Context:** Plan §2.6 “market_discovery timeout: Task exceeded 300s and was cancelled” refers to the **paper-trading** scheduler (`orchestration/scheduler.py`), which wraps market discovery in a 300s timeout. The **intelligence** service does not apply a timeout to its own discovery.
- **Recommendation:** Run sync discovery in a thread with a timeout (e.g. `asyncio.wait_for(asyncio.to_thread(...), timeout=300)`) and log slow or failed discovery; consider aligning timeout with paper-trading (e.g. `market_discovery_timeout_seconds`).

### 2.4 Intelligence enrichment failure only logged (signal engine)

- **Where:** `signals/polymarket/signal_engine.py`: context enrichment calls `intel_api.get_market_intelligence(market.id)` (sync). On exception it logs `intelligence_enrichment_failed` and continues without intelligence.
- **Issue:** No metric or alert when intelligence enrichment fails; strategies may run with `market_intelligence=None` or stale data without visibility.
- **Recommendation:** Add a counter or periodic log of intelligence enrichment success/failure rate; consider exposing a small “last N failures” or rate in a health/diagnostics endpoint.

### 2.5 Possible session/DB usage in analyzer

- **Where:** `data/intelligence/analyzer.py`: `analyze_all_markets()` loads `market_ids` inside a `with self.database.session()` block, then iterates and calls `_analyze_market(market_id)` and `_persist_to_database(...)`.
- **Issue:** If any of these inner calls use a different session or keep references to ORM objects after the session is closed, DetachedInstanceError or “not bound to a Session” can occur (similar to the known `factor_enrichment_failed` / MarketFactorScoreModel issue in the plan).
- **Recommendation:** Audit analyzer (and collector) for session scope and object lifecycle; ensure all DB reads/writes use a single session per operation or explicitly detach/convert to domain objects before leaving the session.

### 2.6 Collector/analyzer scope limits

- **Where:** `data/intelligence/collector.py`: `collect_all()` caps high/medium/low tier at 50/30/20 markets per cycle. `analyzer.py`: `analyze_all_markets()` uses `market_repo.list_open(limit=1000)` then iterates all.
- **Issue:** Collector updates at most 100 markets per run; analyzer can run over up to 1000. If there are more than 1000 open markets, some are never analyzed; if discovery adds many markets, collection coverage may lag.
- **Recommendation:** Document the 100/1000 limits and intended coverage; consider making limits configurable and logging when they are hit (e.g. “analyzed 1000/5000 open markets”).

---

## 3. Component health (summary)

| Component   | Status   | Notes |
|------------|----------|--------|
| **Discovery** | At risk | Sync, no timeout; uses `MarketDiscoveryService` (limit 1000/cycle). Same underlying call as paper-trading discovery that has hit 300s timeout. |
| **Collector** | Limited | Tiered collection (50+30+20 markets/cycle); depends on Gamma/CLOB and DB; condition IDs (0x…) filtered out. |
| **Analyzer** | Depends on DB | Writes to cache + DB; cache only helps inside intelligence process; up to 1000 markets/cycle. |
| **Cache**     | Process-local | In-memory only; not shared with api or paper-trading. |
| **Agent API** | Used correctly in engine | Signal engine uses sync `get_intelligence_api().get_market_intelligence(market.id)` (no await). |
| **HTTP API**  | Bug on some routes | Routes that `await intel_api.get_market_intelligence(...)` are incorrect (sync method). |

---

## 4. What agents/strategies expect vs what is provided

- **Expect (from docs/strategy context):** `market_data.intelligence` / `context.market_intelligence` with quality_score, opportunities, price_trend, etc.; optional historical resolutions for calibration.
- **Provided:** Same data model when enrichment succeeds; data comes from **DB** in paper-trading (cache cold), so freshness depends on intelligence service’s analysis interval (60 min) and DB write latency. If enrichment fails, strategies get `None` and no structured signal that “intelligence was unavailable.”
- **Gaps:** No shared cache for api/paper-trading; no alerting when enrichment fails; no explicit “intelligence freshness” or “last_analyzed_at” in context for strategies to gate on.

---

## 5. Recommendations

### Fixes

1. **API routes:** Stop awaiting sync `get_market_intelligence`. Use `await asyncio.to_thread(intel_api.get_market_intelligence, market_id)` (or an async wrapper) in `/intelligence/continuous/market/{market_id}`, whale-activity, and insider-risk endpoints.
2. **Discovery timeout:** In `IntelligenceOrchestrator.discover_markets()`, run sync discovery in a thread with a timeout (e.g. 300s) and log timeouts/failures.
3. **Session/ORM:** Review analyzer and collector for session boundaries and detached instances; align with pattern used in factor/signal code to avoid “not bound to a Session” errors.

### Observability

4. **Intelligence service stats:** Ensure `/api/intelligence/continuous/stats` (or equivalent) is reachable and returns cache_stats, discovery_stats, collector_stats, analyzer_stats (or document that this is only meaningful when called from a context that can reach the orchestrator; today api service has its own IntelligenceAPI and no orchestrator).
5. **Enrichment metrics:** In signal engine, add a counter or periodic log for intelligence_enrichment success vs failure and, if possible, expose in a small diagnostic payload.
6. **Discovery/analysis duration:** Already logged (discovery_completed, analysis_completed with duration_seconds); consider alerting if duration exceeds a threshold (e.g. discovery > 240s).

### API contracts

7. **Document data source:** Clarify in docs that HTTP `/api/intelligence/*` and signal-engine enrichment read from DB (and, in api, from that process’s cold cache); only the polytrader-intelligence process has a warm cache.
8. **Optional shared cache:** If <50ms response time for api/paper-trading is a goal, consider introducing a shared intelligence cache (e.g. Redis) and wiring `IntelligenceCache` to it when configured.

---

## 6. Links and repo references

- **Docs:** [INTELLIGENCE_SERVICE.md](../INTELLIGENCE_SERVICE.md), [INTELLIGENCE_API.md](../INTELLIGENCE_API.md), [ORDERBOOK_INTELLIGENCE_INTEGRATION.md](../ORDERBOOK_INTELLIGENCE_INTEGRATION.md).
- **Repo:** `src/polytrader/data/intelligence/` (orchestrator, discovery, collector, analyzer, cache, api), `api/routes/intelligence.py`, `scripts/core/start/start_intelligence_service.py`, `railway.toml` (polytrader-intelligence).
- **Plan §2.6:** market_discovery timeout (paper-trading scheduler); factor_enrichment_failed / Session (signal_engine); general log-derived issues.

---

## 7. Proposed issues for Master Issue List

Per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2: propose the following for consolidation into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md). A consolidator will merge and update the Consolidation log.

| ID    | Title | Source | Area | Priority | Suggested test suite |
|-------|-------|--------|------|----------|----------------------|
| M-035 | Intelligence API route awaits sync get_market_intelligence (TypeError / block) | F3 report §2.1 | api | P1 | pytest tests/unit/ tests/integration/ -k intelligence -v; or api area default |
| M-040 | Intelligence cache not shared (api/paper-trading always cold) | F3 report §2.2 | data, api, performance | P2 | Document or add Redis-backed intelligence cache; manual/health check |
| M-041 | Intelligence discovery has no timeout (orchestrator) | F3 report §2.3 | data, orchestration | P2 | Add asyncio.wait_for(asyncio.to_thread(...), timeout=300); pytest or manual |
| M-042 | Intelligence enrichment failure only logged (no metric/alert) | F3 report §2.4 | signals | P2 | Add counter or diagnostic; pytest tests/unit/ -k signal_engine -v |
| M-043 | Intelligence analyzer/collector session scope (DetachedInstance risk) | F3 report §2.5 | data | P2 | Audit session boundaries; pytest tests/unit/analytics/ -v |
