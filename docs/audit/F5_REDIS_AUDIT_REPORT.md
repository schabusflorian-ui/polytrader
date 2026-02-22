# F5 — Redis: Impact and Which Services Use It in Production

**Audit:** Railway 3rd Party Audit (Focused Agent F5)  
**Date:** 2026-02-22  
**Plan reference:** docs/audit/RAILWAY_3RD_PARTY_AUDIT_PLAN.md §4b, docs/audit/RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md F5

**Audit contribution rules:** This report follows [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md). Report is in `docs/audit/` under this filename; no other agent’s report was edited. **Proposed issues** for the Master Issue List are in §8 below — a consolidator will merge them into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) and update the Consolidation log. F5 did not implement fixes or claim issues. No merge to `main` until sponsor sign-off per AGENT_AUDIT_CONTRIBUTION.md §3.

---

## 1. Summary

- **Shared cache (get_cache):** Driven by `CACHE_TYPE=redis` and `REDISHOST` (or `REDIS_HOST`). Config lives in **Railway Dashboard per service**; `railway.toml` does not set these, so which services use Redis in production cannot be inferred from the repo.
- **Leader election:** Uses **REDIS_URL** (optional). Separate from the cache; used for multi-replica HA when set.
- **Components using the global cache:** SignalEngine (market data), MarketContextService (context), API health/cache endpoints. Fallback to in-memory on Redis failure is implemented and logged (`redis_fallback_to_memory`).
- **Impact:** When Redis is used, services share cache and can save ~100–150MB RAM each (per REDIS_DEPLOYMENT.md). When Redis is down, each process falls back to in-memory; no hard failure, but no cross-process sharing and higher memory per service.

---

## 2. Table: Services × Redis Usage (Configured vs Actual)

| Service | Redis cache (intended per docs) | Configured in repo? | Actual in prod |
|--------|----------------------------------|----------------------|-----------------|
| **api** | Yes (REDIS_DEPLOYMENT.md) | No | Unknown — set in Dashboard |
| **paper-trading** | Yes (high impact) | No | Unknown |
| **factor-calculation** | Yes | No | Unknown |
| **data-collection** | Yes | No | Unknown |
| **orderbook-collection** | Yes | No | Unknown |
| **insider-detection** | Yes | No | Unknown |
| **polytrader-whales** | Yes | No | Unknown |
| **whale-monitoring** | Yes | No | Unknown |
| **polytrader-intelligence** | Yes | No | Unknown |

**Config note:** `railway.toml` only documents that services *should* use `CACHE_TYPE=redis` and `REDISHOST=redis-q233.railway.internal` (or production Redis `crossover.proxy.rlwy.net` per audit plan). The plan also states production Redis host is `crossover.proxy.rlwy.net`; docs mention `redis-q233.railway.internal`. Clarify which Redis instance is production (proxy vs internal).

**Recommendation:** Either (a) add a comment in `railway.toml` or `docs/ENVIRONMENT_VARIABLES.md` listing which services are expected to have `CACHE_TYPE=redis` and the canonical Redis host, or (b) export a checklist (e.g. in REDIS_DEPLOYMENT.md) and verify in Dashboard that api, paper-trading, factor-calculation, data-collection (and optionally others) have `CACHE_TYPE=redis` and correct `REDISHOST`/`REDIS_HOST`.

---

## 3. Components Using get_cache() and What They Cache

| Component | File | What is cached | Key pattern | TTL |
|-----------|------|----------------|-------------|-----|
| **SignalEngine** | `signals/polymarket/signal_engine.py` | Market data (OHLCV, indicators, batch-loaded) | `market_data:{market_id}` | 300s (default) |
| **MarketContextService** | `analytics/context/market_context_service.py` | Market context (Tier1/Tier2) | `market_context:{market_id}:{outcome_id or 'market'}` | 300s (default) |
| **API health** | `api/routes/health.py` | Nothing stored; uses get_cache() for /health/cache, /cache/debug, /cache/impact, cache clear | — | — |

**Key prefix:** All keys go through `get_cache()` which uses prefix `polytrader:{environment}:` (see `core/cache.py`). So full keys are e.g. `polytrader:production:market_data:123`.

**Not using get_cache() (local or other):**

- **Leader election** (`orchestration/leader_election.py`): Uses **REDIS_URL** and its own `redis.from_url()` client for leader lock/fencing. Independent of `CACHE_TYPE`/`REDISHOST`.
- **InsiderSignalStrategy**: Uses in-memory `_signal_cache` (dict with TTL 30s).
- **FreshWalletAlerter**, **bias_quantifier**, **ExploitabilityService**, **IC calculator**, **arbitrage_handler**, etc.: Use local TTLCache or in-process caches, not `get_cache()`.

So the **production impact of Redis** for the shared cache is concentrated in:

1. **paper-trading** (SignalEngine + MarketContextService) — fewer DB/API calls, lower latency, shared cache if multiple workers ever share Redis.
2. **api** — MarketContextService and any route that touches context; `/health/cache` and `/health/cache/impact` reflect Redis when the API uses Redis.
3. **factor-calculation** — only if it uses MarketContextService or another path that calls `get_cache()`; factor_calculation_service itself was not seen to call `get_cache()` in this audit (factors are stored in DB and read by signal engine).

So **actual Redis usage in code** is: **SignalEngine** and **MarketContextService**. Both are used in the **paper-trading** flow and in the **api** (e.g. context endpoints). Other services (factor-calculation, data-collection, orderbook-collection, insider-detection, whales, intelligence) do not call `get_cache()` in the traced code paths; enabling Redis for them would only matter if they gain cache-backed features later or run code that uses `get_cache()`.

---

## 4. Impact of Redis Being Down

- **Behavior:** If `CACHE_TYPE=redis` and Redis is unreachable, `get_cache()` catches the exception and creates an **InMemoryCache** per process, and logs `redis_fallback_to_memory` (see `core/cache.py`).
- **Effect:** No crash; each service (or process) uses its own in-memory cache. No cross-service or cross-replica sharing; more memory per process and duplicate work across services.
- **Observability:** Rely on logs (`redis_fallback_to_memory`, `redis_connection_failed`) and `/health/cache` on the API (when API uses Redis). If API does not use Redis, there is no HTTP-visible cache health for the shared cache.

---

## 5. Cost / Memory

- **REDIS_DEPLOYMENT.md:** Expect ~$90–120/month savings when Redis is used (per-service memory reduction ~100–150MB each; Redis service cost ~384MB).
- **Agent 6 report §2:** Recommends ensuring api, paper-trading, factor-calculation, data-collection have `CACHE_TYPE=redis` and correct `REDISHOST` for shared cache and memory savings.

---

## 6. Recommendations

1. **Confirm which services use Redis in production**  
   In Railway Dashboard, for each of api, paper-trading, factor-calculation, data-collection, check that `CACHE_TYPE=redis` and `REDISHOST` (or `REDIS_HOST`) are set. Optionally document the result in REDIS_DEPLOYMENT.md or a one-line table in railway.toml.

2. **Clarify production Redis host**  
   Resolve docs/plan: production Redis is `crossover.proxy.rlwy.net` (audit plan) vs `redis-q233.railway.internal` (railway.toml). Use one canonical host in docs and runbooks.

3. **Ensure critical services use Redis**  
   At minimum: **api** (so `/health/cache` reflects shared cache and hit rates) and **paper-trading** (SignalEngine + MarketContextService). factor-calculation only needs Redis if it starts using `get_cache()`.

4. **Monitor fallback**  
   Ensure `redis_fallback_to_memory` and `redis_connection_failed` are visible in log search/alerting so ops know when Redis is down.

5. **Hit-rate goals**  
   CACHE_VALIDATION.md and Agent 6 suggest targeting >80% hit rate on critical paths. Use `/health/cache` and `/health/cache/impact` (API) to observe Redis stats and hit rate when API is configured with Redis.

6. **Leader election (REDIS_URL)**  
   Separate from cache. If multi-replica HA is used, set REDIS_URL for leader election; can point at the same Redis as cache or a dedicated instance, depending on ops choice.

---

## 7. Links and Repo References

- **Docs:** [REDIS_DEPLOYMENT.md](../REDIS_DEPLOYMENT.md), [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md) §2, [CACHE_VALIDATION.md](../../CACHE_VALIDATION.md), [ENVIRONMENT_VARIABLES.md](../ENVIRONMENT_VARIABLES.md) (CACHE_TYPE, REDIS_*).
- **Repo:** `core/cache.py` (get_cache, RedisCache, fallback), `core/config.py` (cache_type, redis_host, AliasChoices redishost), `api/routes/health.py` (cache health/debug/impact), `signals/polymarket/signal_engine.py` (market data cache), `analytics/context/market_context_service.py` (context cache), `orchestration/leader_election.py` (REDIS_URL), `railway.toml` (Redis comments).

---

## 8. Proposed issues for Master Issue List

A human or consolidator should merge these into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (deduplicate by area + title), then add a row to the **Consolidation log**: "F5_REDIS_AUDIT_REPORT.md merged on &lt;date&gt;; N new issues, M deduplicated."

| Title | Source | Area | Priority | Test suite / verification | Notes |
|-------|--------|------|----------|---------------------------|-------|
| Document which Railway services have CACHE_TYPE=redis (checklist or table in REDIS_DEPLOYMENT.md / railway.toml) | F5_REDIS_AUDIT_REPORT | deployment, config | P2 | Manual: verify Dashboard vs doc; no automated test | §2, §6 rec 1 |
| Clarify production Redis host in docs (crossover.proxy.rlwy.net vs redis-q233.railway.internal) | F5_REDIS_AUDIT_REPORT | docs | P2 | N/A (docs only) | §2 config note, §6 rec 2 |
| Ensure redis_fallback_to_memory and redis_connection_failed visible in log alerting | F5_REDIS_AUDIT_REPORT | observability | P2 | Manual: confirm log search/alert for these events | §6 rec 4 |
