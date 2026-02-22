# Railway Audit — Follow-Up Items

**Purpose:** Action list after Agent 3 (Trading) fixes and report. Use this to prioritize next work.

**Canonical issue and fix status** is in **[docs/audit/MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)**. This doc remains a short action list; for full status and ownership see the Master Issue List and [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md). **After all agent reports are in:** consolidation, deduplication, sign-off queue, and backlog — [AUDIT_NEXT_STEPS.md](AUDIT_NEXT_STEPS.md).

**References:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md), [RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md](RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md), [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md)

---

## 1. Sponsor / process (one-time)

- [ ] **Audit checklist (plan §2.5):** Confirm Railway project/API URL, CLI or log export, DB access (or migration table + schema dump), data-collection entrypoint, list of P0/P1 already fixed.
- [ ] **P0/P1 status (§13):** With sponsor, mark in the audit index which of the 8 component P0 and 17+ async/sync P0 are **fixed** (execution_service, risk_enforcer, trading_loop, kelly, smart_router, risk_manager, api routes, scripts) so future audits don’t re-audit fixed code.
- [ ] **Consolidated deliverables (plan §5):** When all agents are done: executive summary (top 10 risks, top 5 improvements), master issue list (P0/P1/P2 with owner).

---

## 2. Quick wins (logging & safety visibility)

- [ ] **Safety initialization log:** Log once at startup when safety controls are initialized (e.g. `safety_controls_initialized` with non-sensitive flags). See Agent 3 report §4.2 and RAILWAY_VALIDATION_FINDINGS — ensures safety is visible in Railway logs.
- [ ] **Use existing safety endpoint:** Confirm monitoring/runbooks use `GET /api/safety/status` (kill switch, circuit breakers, `trading_halted`). No code change; ops/doc only.

---

## 3. Log-derived issues still open (by area)

| Issue | Owner | Action |
|-------|--------|--------|
| **factor_enrichment_failed** (MarketFactorScoreModel not bound to Session) | Agent 2 (Signals) | **FIXED** — trade_planner now passes plain MarketFactors; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md). |
| **high_latency_detected** (signal_generation_sync 1.3–2.3s) | Agent 2, 6 | Optimize batch/factor usage; add metric + alert at 2s (see Agent 6 §1). |
| **Stale subscriptions** (stale_percentage 96%+) | Agent 1 (Data) | Proposal: verify record_message wiring, configurable threshold; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md) §2.1. |
| **whale_demotion_check_failed** (offset-naive vs offset-aware datetime) | Agent 1, 5 | **FIXED** — whale_activity_tracker normalizes timestamps when loading from DB; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md). |
| **market_discovery** 300s timeout | Agent 1, 6 | Set `MARKET_DISCOVERY_TIMEOUT_SECONDS=600` on Railway; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md) §2.2. |
| **low_factor_coverage** (fresh_pct=0.0) | Agent 1, 2 | Ensure factor-calculation + data-collection run; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md) §2.4. |
| **websocket_connection_closed** | Agent 1 | Optional: log code/reason in websocket_client; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md) §2.5. |
| **Postgres "Connection reset by peer"** | Agent 1, 6 | pool_recycle, internal URL; see [LOG_DERIVED_FIXES_PROPOSAL.md](LOG_DERIVED_FIXES_PROPOSAL.md) §2.3. |

**Already fixed (Agent 3):** PositionRepository `list_open` → `get_all_active_positions`, resolution_monitor slug→numeric + `failure_stage`.

---

## 4. Audit index P0/P1 (execution & risk)

Verify and fix as needed (see `.cursor/audit/000_AUDIT_INDEX.md` and per-component findings):

- [ ] **Execution Service:** Imports (dt, uuid), fail-closed risk (done), paper fallback config (done — `fallback_to_paper_on_error` defaults False).
- [ ] **Trading Loop:** `async with self.database.session()` → use sync context or correct async session (020_async_sync_mixing_findings.md).
- [ ] **Kelly Engine:** Undefined variables (004_kelly_engine_findings.md).
- [ ] **Smart Router:** `market.midpoint` AttributeError (006_smart_router_findings.md).
- [ ] **Risk Manager:** `adjusted_risk`, `time_to_close / 3600` (008_risk_manager_findings.md).
- [ ] **Risk Enforcer:** Position/SELL bug, drawdown check ignored (002_risk_enforcer_findings.md).
- [ ] **Async/sync mixing (17+ P0):** api routes, scripts (020_async_sync_mixing_findings.md).

Re-run execution/risk unit and integration tests after any fix.

---

## 5. Performance & ops (Agent 6)

- [ ] **Signal generation:** Reduce markets/strategies per cycle or async batch persist; ensure factor cache is warm; expose P95 and alert at 2s for `signal_generation_sync`.
- [ ] **market_discovery:** Log duration; add metric (e.g. `polytrader_market_discovery_duration_seconds`); alert if > 250s; consider 600s timeout or incremental discovery.
- [ ] **DB:** Review pool (e.g. `DB_SYNC_POOL_SIZE`), idle timeout, `pool_pre_ping`; use `postgres.railway.internal` from services.
- [ ] **Arbitrage E2E:** Expose P95/P99 on `/api/metrics/metrics`; alert if P95 > 500ms.
- [ ] **Cache:** Ensure main services use `CACHE_TYPE=redis` and `REDISHOST`; expose hit rate on `/health/cache`; target >80% on critical paths.
- [ ] **Right-sizing:** Per Agent 6 §3; monitor data-collection CPU and factor-calculation completion.

---

## 6. Other agents (if not yet run)

- **Agent 1 (Data/DB):** Data flow diagram, migration report, schema/query findings, pipeline_monitor + factor staleness + websocket + Postgres.
- **Agent 2 (Signals):** Signal pipeline diagram, factor_enrichment_failed + high_latency + low_factor_coverage.
- **Agent 4 (Logs):** Log architecture, gap analysis (safety/trading events), levels and rate-limit risk.
- **Agent 5 (Cleanups):** Migration cleanup list, dead/duplicate code, railway.toml and data-collection entrypoint, whale datetime fix.

---

## 7. Focused agents (optional, plan §4b)

- **F1–F6:** Insiders, Factors, Intelligence, Orderbook data, Redis, Retention policy — see `docs/audit/RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md` if that file exists, or plan §4b for prompts.

---

## Summary: what to do next

1. **Immediate:** Sponsor checklist (§1) and P0/P1 status so everyone knows what’s fixed.
2. **Quick:** Add `safety_controls_initialized` startup log (§2).
3. **By area:** Tackle remaining log-derived issues (§3) and audit index P0/P1 (§4) in priority order.
4. **Performance:** Apply Agent 6 recommendations (§5) — metrics, discovery timeout, DB pool, cache.
5. **As needed:** Run or complete Agents 1, 2, 4, 5 (§6) and produce consolidated deliverables (plan §5).
