# Full Trading Capability — What’s Next and Follow-Up

**Purpose:** Single reference for what’s needed to reach full trading capability (paper or live on Railway) and what to follow up on after the Railway 3rd party audit.  
**Sources:** Audit plan §5, Agent 1–6 reports, `.cursor/audit/000_AUDIT_INDEX.md`, and recent fixes.

**Canonical issue and fix status** is in **[docs/audit/MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)**. This doc remains a short action list; for full status and ownership see the Master Issue List and [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md).

---

## 1. What needs to be done for full trading capability

Full trading capability means: data flowing, signals generated, risk checks applied, orders placed (paper or live), positions reconciled, and no blocking runtime bugs. Below is a prioritized checklist.

### 1.1 Blocking: confirm and fix remaining P0 (audit index)

The audit index lists **8 component P0** and **17+ async/sync P0** as “MUST FIX BEFORE PRODUCTION.” Several have been fixed in agent audits; the rest must be confirmed and fixed.

| Area | P0 item | Status / action |
|------|---------|------------------|
| **Execution service** | Missing `dt`, `uuid` imports | **Fixed** (imports present in execution_service.py). |
| **Execution service** | Fail-open risk validation | **Fixed** (Agent 3: fail-closed, RiskLimitExceededError). |
| **Execution service** | Silent paper fallback on CLOB failure | **Follow-up:** Make explicit/configurable (e.g. env to disallow paper fallback in production). |
| **Trading loop** | `async with self.database.session()` TypeError | **Verify:** Codebase has `with self.database.session()` (sync) at line 575; confirm no remaining `async with` on sync session. |
| **Kelly engine** | Undefined variables (effective_entry_price, current_regime, etc.) | **Follow-up:** Fix per 004_kelly_engine_findings.md. |
| **Smart router** | `market.midpoint` AttributeError | **Follow-up:** Fix per 006_smart_router_findings.md (sensible fallback). |
| **Risk manager** | Undefined `adjusted_risk`; `time_to_close/3600` TypeError | **Follow-up:** Fix per 008_risk_manager_findings.md. |
| **Risk enforcer** | Position calculation ignores order side (SELL bug) | **Follow-up:** Fix per 002_risk_enforcer_findings.md. |
| **Async/sync (cross-component)** | 17+ P0 in trading_loop, api routes, scripts (e.g. `database.get_session()`, `async with db.session()`) | **Follow-up:** Audit 020_async_sync_mixing_findings.md; fix each call site. |

**Action:** With the sponsor, agree which P0 are already fixed (input 13). Then systematically fix and test remaining P0 from the findings files above. Re-run execution/risk and paper-trading tests after each change.

### 1.2 Data and pipeline (must be healthy)

| Requirement | Status / action |
|-------------|------------------|
| **Data-collection running** | Entrypoint fixed (start-data-collection.sh → start_unified_collection.py). Ensure the service is deployed and stays up. |
| **OHLCV and orderbook limits** | Capped on Railway path (e.g. ohlcv-limit 500); CLOB token IDs used. Monitor for `websocket_connection_closed` and `subscription_health_check` (stale %). |
| **Factor-calculation running** | Service must run so `market_factor_scores` has fresh rows. If `low_factor_coverage` (fresh_pct=0.0), check `factor_calculation_no_markets` and data-collection/discovery. |
| **Market discovery** | Can time out at 300s. Set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` on Railway if needed; implemented configurable timeout. |
| **Postgres stability** | Use `DB_POOL_RECYCLE_SECONDS=600` (default) and internal URL; reduces “Connection reset by peer.” |

### 1.3 Safety and observability

| Requirement | Status / action |
|-------------|------------------|
| **Safety diagnostic** | `GET /api/safety/status` exists (Agent 3). Use it in runbooks and monitoring. |
| **Safety logging** | Log once at startup when safety controls are initialized; keep order-path events (e.g. order_blocked_by_risk_enforcer, order_executed). See Agent 4 report for levels and rate limits. |
| **Log-derived issues (log visibility)** | Ensure critical events are not dropped by Railway log level/rate limits (RAILWAY_LOG_LEVEL, 500 logs/sec). |

### 1.4 Performance (non-blocking but important)

| Item | Action |
|------|--------|
| **Signal generation latency** | 1.3–2.3s; at or over 2s target. Keep factor-calculation healthy; consider preloading factor_cache on sync path or reducing markets/strategies per cycle (Agent 2, 6). |
| **Arbitrage E2E** | Not yet measured in production. Expose P95/P99 (e.g. from get_e2e_latency_tracker) and alert if P95 > 500ms (Agent 6). |
| **DB P95** | Target 50ms; add query metrics or use pg_stat_statements if resets persist after pool_recycle fix. |

---

## 2. Issues to follow up on

### 2.1 High priority (correctness and stability)

1. **P0/P1 from audit index**  
   - Confirm with sponsor which of the 8 component P0 and 17+ async/sync P0 are fixed (input 13).  
   - Fix remaining: Kelly (004), Smart router (006), Risk manager (008), Risk enforcer (002), and async/sync (020).  
   - Re-run tests after each fix.

2. **Execution service paper fallback**  
   - CLOB failure currently falls back to paper with a warning. Make this explicit and configurable (e.g. env to disallow paper fallback in production) per audit and RAILWAY_VALIDATION_FINDINGS.

3. **Resolution monitor “Market not found”**  
   - Agent 3 added `failure_stage` to `resolution_check_failed`. If the message still appears, use logs to distinguish Gamma vs DB vs settlement and fix or document.

4. **Factor staleness (low_factor_coverage)**  
   - If fresh_pct stays 0.0, ensure factor-calculation service is running and has markets (data-collection/discovery). Use new `factor_calculation_no_markets` log to diagnose.

5. **Whale datetime (whale_demotion_check_failed)**  
   - Fixed in Agent 5 (whale_activity_tracker UTC-aware). Verify in production logs.

### 2.2 Medium priority (operational and performance)

6. **market_discovery timeout**  
   - Set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` on Railway if timeouts continue. Optionally make discovery incremental or warm cache at startup (Agent 6).

7. **Postgres “Connection reset by peer”**  
   - After `DB_POOL_RECYCLE_SECONDS=600` and internal URL, if resets persist: add connection health checks, backoff on reset, and review total connections per service (Agent 1, 6).

8. **Stale subscriptions (subscription_health_check 96%+)**  
   - Symptom of WebSocket/collection issues. Keep OHLCV/orderbook limits capped; ensure CLOB token IDs and reconnection logic are correct (Agent 1, OHLCV root cause doc).

9. **Signal generation latency**  
   - Keep factor cache warm; consider batch factor preload for sync path and/or reduce markets/strategies per cycle (Agent 2, 6).

10. **Safety visibility in logs**  
    - Ensure `safety_controls_initialized` (or equivalent) and key order-path events are logged and not dropped by rate limits (Agent 4).

### 2.3 Lower priority (cleanup and cost)

11. **Migration and config cleanup**  
    - Agent 1 and 5: document 040/026 variants; optional archive of SQLite-only migrations. Keep railway.toml and start commands aligned.

12. **RegimeDetector duplicates**  
    - Audit index: consolidate to one version (e.g. signals) per 009_regime_detector_duplicates.md.

13. **Redis and cache**  
    - Confirm CACHE_TYPE=redis and REDISHOST on services that need it; monitor hit rates and cost (Agent 6, focused agent F5).

14. **Railway cost and right-sizing**  
    - Agent 6 report: review resource allocation (CPU/memory per service), cron vs always-on, backup retention.

---

## 3. Suggested order of work

1. **Confirm P0 status** with sponsor (input 13); fix any remaining component and async/sync P0; run execution/risk and paper-trading tests.  
2. **Verify data pipeline** on Railway: data-collection, factor-calculation, and discovery healthy; no persistent factor staleness or discovery timeouts.  
3. **Harden execution and safety:** explicit paper fallback policy, safety startup log, and use of `/api/safety/status` in runbooks.  
4. **Then:** performance tuning (signal latency, E2E metrics, DB), cleanup (migrations, RegimeDetector), and cost/right-sizing.

---

## 4. References

| Doc | Content |
|-----|--------|
| [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) | Scope, inputs, §2.6 log-derived issues, §5 consolidated deliverables. |
| [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md) | P0/P1/P2 list and findings file paths. |
| [AGENT_1_DATA_DB_REPORT.md](AGENT_1_DATA_DB_REPORT.md) | Data flows, migrations, pool/recycle, factor no-markets, discovery timeout. |
| [RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md](RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md) | Order path, tail positions, resolution monitor, safety endpoint. |
| [RAILWAY_AGENT_2_SIGNAL_REPORT.md](RAILWAY_AGENT_2_SIGNAL_REPORT.md) | Signal pipeline, factor_enrichment_failed fix, latency. |
| [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md) | Bottlenecks, cache, Railway sizing. |
| [RAILWAY_VALIDATION_FINDINGS.md](../RAILWAY_VALIDATION_FINDINGS.md) | Safety controls and DB access. |
