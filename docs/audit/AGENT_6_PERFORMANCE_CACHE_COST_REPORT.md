# Agent 6 — Performance, Cache, and Cloud Spend Report

**Audit:** Railway 3rd Party Audit  
**Agent:** Performance & cost audit agent  
**Date:** 2026-02-22  
**Plan reference:** docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md §3 Agent 6

---

## 1. Performance summary vs targets and bottleneck list

### 1.1 ARCHITECTURE.md latency targets (reference)

| Metric | Target | Rationale |
|--------|--------|------------|
| Arbitrage E2E (WebSocket → Order) | P95 < 500ms, P99 < 1s | Opportunities close in 1–5s |
| Batch Signal Generation | P95 < 2s | Non-latency-critical; Prometheus alert threshold |
| Database Query | P95 < 50ms | Cumulative impact on E2E |
| Jitter (stddev) | < 100ms | Execution consistency |
| Trading Loop Cycle | Every 10s | Orchestration overhead |

Component latency budget (arbitrage path): WebSocket→Detection <50ms, Detection→Signal <50ms, Signal→Risk <100ms, Risk→Order <50ms, Order→CLOB <100ms, CLOB round-trip ~150–250ms (external).

### 1.2 Current state vs targets (log-derived and code analysis)

| Metric | Target | Observed / code | Status |
|--------|--------|------------------|--------|
| **signal_generation_sync** | P95 < 2s | 1.3s–2.3s (high_latency_detected when >1s) | **At/over target** — warnings fire; P95 may exceed 2s |
| **market_discovery** | Completes within 300s | Task exceeded 300s and was cancelled (scheduled_task_timeout) | **Bottleneck** — hits scheduler timeout |
| **Postgres** | P95 < 50ms, stable | "Connection reset by peer" in logs | **Stability risk** — connection/pool or network |
| **Arbitrage E2E** | P95 < 500ms | Not directly measured in logs; headroom ~275ms per ARCHITECTURE | **Unverified** — need metrics |

### 1.3 Bottleneck list

1. **Signal generation sync (1.3–2.3s)**  
   - **Where:** `signal_engine.py` — `generate_signals_sync()` wrapped in `latency_tracker.measure("signal_generation_sync")`; includes per-market loop, strategy evaluation, DB persist.  
   - **Cause:** Many markets × many strategies, sync DB/API work inside the measured block; possible N+1 or missing factor cache (low_factor_coverage fresh_pct=0.0).  
   - **Recommendation:** Reduce markets/strategies per cycle, ensure factor-calculation service is healthy so factor_cache is warm; consider async batch persist outside the measured span; add P95/P99 to Prometheus and alert at 2s.

2. **market_discovery 300s timeout**  
   - **Where:** `orchestration/scheduler.py` — `add_periodic_task(..., timeout_seconds=300)`; task runs `MarketTasks.discover_markets_task()` → `MarketDiscoveryService.discover_markets()` (sync, run via `asyncio.to_thread`).  
   - **Cause:** Cold cache, Gamma API pagination, processing thousands of markets with outcomes (I/O heavy). Comment in `trading_loop.py` (lines 640–643) explicitly documents this.  
   - **Recommendation:** (a) Increase timeout to 600s for discovery-only runs if acceptable for ops; (b) make discovery incremental and/or paginated with smaller batches so no single run exceeds 300s; (c) warm cache at startup (e.g. run discovery once during init with longer timeout); (d) add metrics for discovery duration and log when >200s to catch regressions. Coordinate with Agent 1 (data flows) for discovery/ingestion tuning.

3. **Postgres "Connection reset by peer"**  
   - **Where:** DB server side; observed in production logs.  
   - **Cause:** Idle timeouts, pool exhaustion, or network drops between app and Postgres.  
   - **Recommendation:** Railway services should use the internal URL `postgres.railway.internal:5432` and set `DB_SYNC_POOL_SIZE` / `DB_ASYNC_POOL_SIZE` (and optionally `DB_POOL_RECYCLE_SECONDS`, e.g. 1800) so total connections stay under the DB limit; `pool_pre_ping` and `pool_recycle` in `data/storage/database.py` reduce "Connection reset by peer". Agent 1 covers schema/pool; add connection health checks and backoff on reset if resets persist.

4. **High-latency alert threshold**  
   - **Where:** `core/latency_tracker.py` — logs `high_latency_detected` when `latency_ms > 1000.0` (1s).  
   - **Note:** Batch signal generation target is P95 < 2s, so 1s is a reasonable early warning; no change required unless you want to align the threshold to 2s for this operation only.

### 1.4 Where to measure (recommendations)

- **Arbitrage E2E:** Already instrumented via `get_e2e_latency_tracker()` in `arbitrage_handler.py` and `realtime_arbitrage_detector.py`; expose P95/P99 on `/api/metrics/metrics` and alert if P95 > 500ms.  
- **DB P95:** Add optional span or middleware for DB queries (or use DB-side pg_stat_statements) and export P95; target 50ms.  
- **Signal sync:** Already measured; ensure Prometheus scrapes `polytrader_latency_seconds` and set alert at 2s for `signal_generation_sync`.  
- **market_discovery:** Log duration on completion and add a metric (e.g. `polytrader_market_discovery_duration_seconds`); alert if > 250s.

---

## 2. Cache usage and recommendations

### 2.1 Current cache architecture

- **Abstraction:** `src/polytrader/core/cache.py` — `Cache` ABC with `InMemoryCache` and `RedisCache`.  
- **Selection:** `get_cache()` uses `settings.cache_type` and `settings.redis_host`; if `cache_type == "redis"` and Redis is unreachable, falls back to `InMemoryCache`.  
- **Railway:** Redis host from plan: `crossover.proxy.rlwy.net` (production). Config: `CACHE_TYPE=redis`, `REDISHOST` (or `redis_host`) set per service.  
- **Health:** `/health/cache` and cache impact (e.g. hit rate) referenced in docs (`docs/API_REFERENCE.md`, `CACHE_VALIDATION.md`, `railway.toml` comments).

### 2.2 Cache usage by component (from codebase)

| Component | Usage | TTL / size | Notes |
|-----------|--------|------------|--------|
| **SignalEngine** | Market data cache | 300s (configurable) | In-engine cache; can use global `get_cache()` if wired |
| **MarketContextService** | Tier1/Tier2 context | 300s | Soft timeout 300s for Tier2 |
| **Strategy registry** | Strategy list / config | 300s | signal_registry.py |
| **IC calculator** | IC results | 300s | ic_calculator.py |
| **ExploitabilityService** | Exploitability data | 300s | 300s |
| **FreshWalletAlerter** | Market info | TTLCache 1000, 300s | In-memory |
| **Config** | cache_default_ttl, cache_maxsize | Defaults 300s, 1000 entries | core/config.py |

Many components use 300s (5 min) TTL; some use local TTLCache instead of the global cache abstraction.

### 2.3 Recommendations

- **Redis:** Ensure all latency- and memory-sensitive services (api, paper-trading, factor-calculation, data-collection) have `CACHE_TYPE=redis` and correct `REDISHOST` so they share the same cache and reduce per-service memory (~100–150MB each per REDIS_DEPLOYMENT.md).  
- **Keys:** Use consistent prefix (already `polytrader:{environment}:` in `get_cache()`). Avoid unbounded key growth (e.g. per-market keys with no eviction beyond TTL).  
- **TTLs:** 300s is reasonable for market/context data; keep as-is unless you have evidence of staleness (then reduce) or unnecessary load (then increase).  
- **Hit rate:** Expose hit rate on `/health/cache` or `/health/cache/impact` and target >80% for critical paths (see CACHE_VALIDATION.md).  
- **Fallback:** Current fallback to in-memory on Redis failure is correct; ensure logging of `redis_fallback_to_memory` is visible so ops know when Redis is down.  
- **Local caches:** Where components use their own TTLCache (e.g. FreshWalletAlerter), consider moving to global cache for consistency and to reduce memory under Redis.

---

## 3. Railway cost/right-sizing table and recommendations

### 3.1 Resource table (from railway.toml and plan §1.2)

| Service | Memory | CPU | Replicas | Start | Notes |
|---------|--------|-----|----------|--------|--------|
| **api** | 3072 MB | 0.5 | 1 | run-migrations + uvicorn :8080 | 3GB for ML imports |
| **paper-trading** | 2048 MB | 1 | 1 | start_paper_trading_with_monitoring.py | Critical path |
| **data-collection** | 768 MB | 1 | 1 | start_data_collection.py | Highest CPU usage noted (2293 vCPU-min) |
| **factor-calculation** | 1536 MB | 1 | 1 | run-migrations + factor service | 1.5GB |
| **orderbook-collection** | 384 MB | 0.5 | 1 | snapshot 60s, limit 200 | |
| **insider-detection** | 768 MB | 0.5 | 1 | run-insider-detection.py | |
| **polytrader-whales** | 384 MB | 0.25 | 1 | run-migrations + start-whales.sh | |
| **whale-monitoring** | 384 MB | 0.25 | 1 | start-whale-monitoring.sh | |
| **polytrader-intelligence** | 384 MB | 0.25 | 1 | start_intelligence_service.py | |
| **backup-daily / backup-weekly** | — | — | 1 each | Cron 2 AM UTC / 3 AM Sun | NEVER restart |
| **backtest** | 8192 MB | 4 | 0 | run_research_railway.py | Off by default |

### 3.2 Right-sizing and cost recommendations

- **api (3GB):** Documented as needed for ML library imports during strategy registration; keep unless strategy loading is moved to a separate worker. If possible, lazy-load heavy ML so API can start with less RAM and scale after first request.  
- **paper-trading (2GB, 1 vCPU):** Appropriate for the trading loop; no reduction recommended until signal_generation_sync and discovery are optimized.  
- **data-collection (768MB, 1 vCPU):** Highest CPU consumer; if CPU is consistently high, consider 1.5 vCPU or 2 vCPU before adding replicas (replicas could duplicate ingestion).  
- **factor-calculation (1.5GB):** Align with factor staleness (low_factor_coverage); ensure it has enough CPU/memory to finish within tier intervals so paper-trading sees fresh factors.  
- **Small services (384–768MB, 0.25–0.5 vCPU):** Already right-sized in comments (“reduced from 512MB/1GB”); monitor for OOM or CPU throttling.  
- **backtest (0 replicas):** Correct to leave off when not running; 8GB/4 vCPU is appropriate for research runs.  
- **Redis:** Use Railway-managed Redis (crossover.proxy.rlwy.net); no separate Redis service in railway.toml (per comments).  
- **Cron backups:** NEVER restart policy is correct; no change.

### 3.3 Cost optimization summary

- Use **Redis** for all main app services to reduce per-service memory and avoid over-provisioning.  
- **No replicas** for trading-critical services (paper-trading, etc.) to avoid duplicate orders; keep at 1.  
- Consider **spot/preemptible** for non-critical workers (e.g. intelligence, whale-monitoring) if Railway supports it, to reduce cost.  
- **Monitor** data-collection CPU and factor-calculation completion time; right-size only with data.

---

## 4. Log-derived issues chased (Agent 6 scope)

| Issue | Location | Action |
|-------|----------|--------|
| **high_latency_detected** (signal_generation_sync 1.3–2.3s) | latency_tracker.py, signal_engine.py | Documented in §1.2–1.3; recommend metrics + alert at 2s and optimize batch/factor usage. |
| **market_discovery** 300s timeout | scheduler.py, market_tasks.py, trading_loop.py | Documented in §1.3; recommend longer timeout or incremental discovery; coordinate with Agent 1. |
| **Postgres connection reset by peer** | DB/server | Documented in §1.3; recommend pool and connectivity review with Agent 1. |

---

## 5. Deliverables checklist

- [x] **Performance summary vs targets and bottleneck list** — §1  
- [x] **Cache usage and recommendations** — §2  
- [x] **Railway cost/right-sizing table and recommendations** — §3  

---

## 6. References

- ARCHITECTURE.md (latency targets, component budget, external latency)  
- docs/deployment/RAILWAY_PERFORMANCE_TRACKING_GUIDE.md  
- docs/REDIS_DEPLOYMENT.md  
- docs/DATABASE_PERFORMANCE.md  
- railway.toml (service definitions, Redis comments)  
- src/polytrader/core/cache.py, latency_tracker.py  
- .cursor/audit/000_AUDIT_INDEX.md (P2 signal engine latency tracking)
