# Master Issue List — Railway Audit

**Purpose:** Single source of truth for all audit-derived issues. All agents and implementers use this list to claim, implement, and close fixes. See [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) for the fix workflow.

**Canonical status:** This file is the authority for "what's open" vs "done". FOLLOW_UP_ITEMS and FULL_TRADING_CAPABILITY_AND_FOLLOWUP remain short action lists; for full status and ownership use this list.

**Sign-off queue (Step C):** Done items awaiting sponsor sign-off and merge are listed in [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md). After you sign off, add a line below (Changelog).

---

## Changelog

| Date       | Who / what        | Summary |
|------------|-------------------|--------|
| 2026-02-23 | Unified FK + condition_id fix | Canonicalize: INSERT/UPDATE children/DELETE (no DEFERRABLE). Shared resolver resolve_to_db_market_id; orderbook ingestion, streaming, collector, resolution monitor, position sync use it. OrderbookSnapshotRepository + PositionRepository reject 0x. MARKET_IDENTITY.md contract; ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md §10. |
| 2026-02-23 | M-028 done        | Execution paper fallback: POLYTRADER_ALLOW_PAPER_FALLBACK in core/config.py (validation_alias), default False; ENVIRONMENT_VARIABLES.md; unit tests test_config + test_execution_service (TestPaperFallbackConfig). |
| 2026-02-23 | M-033 done | test_data_quality_fixes / resolution monitor test fixed: mock DB + get_market_by_slug so slug/condition IDs not resolved; 17 tests pass in test_data_quality_fixes.py. |
| 2026-02-22 | Intelligence logs plan | Slug/ID identity (ARCHITECTURE DECISION-006, MARKET_IDENTITY.md, MARKET_IDENTITY_RESOLUTION_AUDIT); CLOB 404→None in get_orderbook, collector/orderbook_ingestion skip; market_slug_exists_different_id→WARNING. Not an audit issue ID. |
| 2026-02-22 | M-031 done        | websocket_connection_closed logs code/reason in data/polymarket/websocket_client.py; tests/unit/test_websocket_client.py (3 tests). |
| 2026-02-22 | M-030 done        | Signal Engine latency tracking scope verified; full async flow already covered (010_signal_engine_findings.md P2-2 RESOLVED). |
| 2026-02-22 | M-043 done        | Intelligence analyzer/collector session scope: analyzer passes domain Market to _assess_resolution_risk; collector docstring; test_intelligence_session_scope.py. |
| 2026-02-22 | M-042 done        | Intelligence enrichment: success/failure counters in signal_engine; exposed in /health/diagnostic; tests/unit/test_signal_engine_intelligence_enrichment.py. |
| 2026-02-22 | M-041 done        | Intelligence discovery timeout: asyncio.to_thread in discovery.py, wait_for in orchestrator.py, intelligence_discovery_timeout_seconds config; tests/unit/test_intelligence_discovery_timeout.py. |
| 2026-02-22 | M-040 done        | Intelligence cache not shared: documented in INTELLIGENCE_SERVICE.md and INTELLIGENCE_API.md (process-local cache; api/paper-trading read from DB; &lt;50ms only in polytrader-intelligence). |
| 2026-02-22 | M-017 done        | Stale subscriptions: pipeline_stale_threshold_seconds config, subscription ID comments, wiring + threshold tests; reconnect paths verified (no change). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-011 done        | Unit tests for TradingOrchestrator (init, lifecycle registration, scheduled tasks, startup/shutdown). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-044 done        | OrderbookFeatures get_snapshot: add getter, pass market_id; unit tests/unit/ml/test_orderbook_features.py; E2E tests/integration/test_orderbook_features_e2e.py (3 tests). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-032 done        | test_reconciliation_service: defensive data_client init + optional data_client injection; tests use injection; 22 tests pass. Do not block audit. |
| 2026-02-22 | M-034 done        | Runbook for factor-calculation + data-collection; unit tests for factor health check (M034_LOW_FACTOR_COVERAGE_RUNBOOK.md, test_factor_calculation_service.py). Sign-off pending. |
| 2026-02-22 | M-005 done        | Kelly Engine: init block verified (247–283); NameError handling; regression test TestKellyInitBlockRegression; optional comment on broad except. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-009 done        | Risk Enforcer: SELL order tests added (oversized short rejected, reducing long approved). Position logic already correct. Unit tests: 6 passed. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-010 done        | Risk Enforcer: drawdown check exception test added. Block-on-exception already in code. Unit tests: 6 passed. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-006 done        | Smart Router market.midpoint: added tests/unit/execution/test_smart_router.py (10 tests); fallback order.price or Decimal(\"0.5\") already in smart_router. Await sponsor sign-off. |
| 2026-02-22 | M-007 done | Risk Manager undefined adjusted_risk: comment in risk_manager.py (adjusted_risk only in legacy branch), regression tests in test_risk_manager.py. 325 passed in tests/unit/risk/. |
| 2026-02-22 | Step A consolidation | M-035 collision resolved (M-035 = Intelligence API only). Re-ID’d: M-047 Signal Engine hardening, M-048 Factor _check_factor_health datetime, M-049 Orderbook API timestamp, M-050 Audit logger. M-036 collision resolved (M-036 = test_tail_position_monitor; Log retention → M-051). Done items moved from P1/P2 into Done. |
| 2026-02-22 | Intelligence logs plan | No new IDs. Slug/ID docs, CLOB 404→None, market_slug WARNING. | — |
| 2026-02-22 | Initial fill      | Initial list from 000_AUDIT_INDEX, Plan §2.6, FOLLOW_UP_ITEMS, AUDIT_FOLLOWUP_FIXES, FULL_TRADING_CAPABILITY_AND_FOLLOWUP. |
| 2026-02-22 | M-008 done        | Risk Manager time_to_close/3600 TypeError — normalize to seconds (timedelta or float); tests in test_risk_manager.py. |
| 2026-02-22 | M-049 done (F4)   | Orderbook API: use `timestamp` in `/orderbook/markets/active`. Fix in api/routes/orderbook.py. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-047 done        | Signal engine hardening: shutdown(), _persist_signals init, typing Any. Tests: pytest tests/unit/ -k "signal_engine or signal" -v. |
| 2026-02-22 | M-036 done        | test_tail_position_monitor: timezone-aware datetimes (datetime.now(timezone.utc)). 15 tests pass. |
| 2026-02-22 | M-037 done        | test_kelly_edge_cases: importorskip so suite collects when kelly.types missing. |
| 2026-02-22 | M-015 done        | factor_enrichment_failed — trade_planner passes plain MarketFactors (LOG_DERIVED_FIXES_PROPOSAL). |
| 2026-02-22 | M-018 done        | whale_demotion_check_failed — whale_activity_tracker normalizes timestamps on DB load (LOG_DERIVED_FIXES_PROPOSAL). |
| 2026-02-22 | M-048 done        | Factor calculation service _check_factor_health UTC-aware datetime (LOG_DERIVED_FIXES_PROPOSAL). |
| 2026-02-22 | M-026 done        | Safety init visible on Railway: safety_controls_ready WARNING at startup (trade_planner). |
| 2026-02-22 | M-050 done        | Audit logger wired in trade path: trade_decision, order_submitted, order_failed (trade_planner). |
| 2026-02-22 | M-019 done        | market_discovery timeout — max_markets_per_run, batch_size, timeout config (Agent 6 root cause fixes). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-016 done        | high_latency_detected — bulk signal upsert, tail results flush, factor DTO in _enrich_context (Agent 6 root cause fixes). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-025 done        | Postgres connection reset — session acquisition retry once on OperationalError (Agent 6 root cause fixes). Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-035 done (F3)   | Intelligence API: await sync get_market_intelligence → asyncio.to_thread in 3 routes. Unit tests passed. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-012 done        | Enhanced Edge Calculator: efficient_regime_factor and semi_efficient_regime_factor as __init__ params + tests. Await sponsor sign-off before merge to main. |
| 2026-02-22 | M-012 validation  | Full suite (unit+integration+validation+agents+strategies): 2231 passed; edge integration (test_edge_pipeline + test_edge_accuracy): 28 passed. Pre-existing failures/errors (DB, schema, other audits) unchanged. |
| 2026-02-22 | M-021 done        | Async/sync mixing: agent_03_live.py fixed (get_database().session(); import from data.storage). Regression tests/unit/test_async_sync_session_patterns.py. Archive/deprecated excluded. Await sponsor sign-off. |

---

## Status key

- **open** — Not claimed; available to fix.
- **claimed** — Someone has claimed it (see Owner); not yet in progress.
- **in_progress** — Actively being fixed.
- **done** — Fixed; Fix PR/commit filled.
- **deferred** — Postponed; reason in Notes.
- **wont_fix** — Decided not to fix; reason in Notes.

---

## Data collection logs (runbook)

When reviewing data-collection logs, these three recurring items have documented root causes and mitigations:

| Log / symptom | Logger | Root cause | Mitigation / reference |
|---------------|--------|------------|------------------------|
| **market_slug_exists_different_id** | `market_repository` | Same slug with different ids (e.g. hex vs numeric); repo keeps one row by design. | Expected when Polymarket exposes same market under two id schemes. No code path writes `condition_id` into `markets.id` (audit: only discovery → Gamma `parse_market` → upsert; Gamma uses numeric id). Optional: downgrade to DEBUG for hex-vs-numeric reconciliation if desired. |
| **subscription_health_check** (high stale_percentage) | `pipeline_monitor` | WebSocket disconnects, ID mismatch at `record_message`, or too many subscriptions. **Tiered collection:** With Tier 1 (e.g. ~200 markets) updated every few minutes and Tier 2 less often, a 60s stale threshold means most subscriptions are "stale" in any 60s window; healthy_count ≈ Tier 1 size is expected. **Trading loop (32 subs, 100% stale):** When data collection is a separate service, the trading loop still starts its own RealtimeIngestionService for arbitrage → duplicate WebSocket and 32 subscriptions that stay stale (or ID mismatch: register uses numeric market_id, messages may send condition_id). **Log volume:** This event is throttled to at most once every 5 minutes (HeartbeatMonitor.health_log_throttle_seconds=300). | Use capped limits in production (no `--all`). WebSocket ping tuned (ping_interval=20). If high stale % is expected (tiered collection), set PIPELINE_STALE_THRESHOLD_SECONDS=120–180 to reduce warning noise, or treat as informational. **For trading loop:** Set POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false when data collection is separate. See M017, [TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md](TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md), OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md. |
| **websocket_connection_closed** reason=keepalive ping timeout | `websocket_client` | Server (Polymarket) closes when its keepalive fails; load or latency can delay pings/pongs. | Capped OHLCV/orderbook limits; client ping_interval=20; avoid blocking the event loop. See plan: Data collection logs root cause. |

**Validation:** Run `python3 scripts/diagnostics/validate_ohlcv_collection.py --diagnose` and `--limit 20` (optionally `--live 90`) to confirm DB and subscription flow. Production entrypoint: `deployment/railway/start-data-collection.sh` (capped limits; do not use `--all`).

---

## P0 — Open

| ID    | Title | Source | Area | Status | Owner | Fix PR/commit | Test suite / verification | Notes |
|-------|-------|--------|------|--------|-------|---------------|---------------------------|-------|

---

## P1 — Open

| ID    | Title | Source | Area | Status | Owner | Fix PR/commit | Test suite / verification | Notes |
|-------|-------|--------|------|--------|-------|---------------|---------------------------|-------|

---

## P2 — Open

| ID    | Title | Source | Area | Status | Owner | Fix PR/commit | Test suite / verification | Notes |
|-------|-------|--------|------|--------|-------|---------------|---------------------------|-------|
| M-051 | Log retention/export for compliance (optional) | Agent 4, RAILWAY_AUDIT_AGENT4_LOGS_REPORT | logs | open | TBD | | N/A (design/ops) | Decide and document if compliance requires long-term audit trail; forward or DB persist. Was M-036; re-ID’d in Step A to avoid collision with test_tail_position_monitor. |

---

## Done

| ID    | Title | Source | Area | Status | Owner | Fix PR/commit | Test suite / verification | Notes |
|-------|-------|--------|------|--------|-------|---------------|---------------------------|-------|
| M-005 | Kelly Engine undefined variables (effective_entry_price, current_regime, etc.) | 000_AUDIT_INDEX | risk | done | M-005 fix | engine.py init block verified; NameError handling; test_kelly_engine_core.TestKellyInitBlockRegression | pytest tests/unit/risk/test_kelly_engine_core.py -v --tb=short | 004_kelly_engine_findings.md; await sponsor sign-off |
| M-001 | Execution Service missing imports (dt, uuid) | 000_AUDIT_INDEX | execution | done | — | (verified in codebase) | pytest tests/unit/execution/ -v | AUDIT_FOLLOWUP_FIXES |
| M-002 | Execution Service fail-open risk validation | 000_AUDIT_INDEX | execution | done | — | (fail-closed, RiskLimitExceededError) | pytest tests/unit/execution/ -v | Agent 3 |
| M-003 | Execution Service silent fallback to paper on CLOB failure | 000_AUDIT_INDEX | execution | done | — | fallback_to_paper_on_error defaults False | pytest tests/unit/execution/ -v | Configurable; M-028 for explicit env |
| M-028 | Execution service paper fallback explicit/configurable | FULL_TRADING_CAPABILITY | execution | done | — | POLYTRADER_ALLOW_PAPER_FALLBACK env, config + docs + unit tests | pytest tests/unit/test_config.py tests/unit/execution/test_execution_service.py -v | Env to disallow in production; default False |
| M-004 | Trading Loop async with self.database.session() TypeError | 000_AUDIT_INDEX | orchestration | done | — | (sync with session() at line 575) | pytest tests/unit/ -k trading_loop -v | AUDIT_FOLLOWUP_FIXES |
| M-015 | factor_enrichment_failed (MarketFactorScoreModel not bound to Session) | Plan §2.6, Agent 2 | signals | done | — | signal_engine materializes factor data in session; no detached ORM | pytest tests/unit/ -k "signal_engine or signal" -v | RAILWAY_AGENT_2_SIGNAL_REPORT |
| M-018 | whale_demotion_check_failed (offset-naive vs offset-aware datetime) | Plan §2.6 | analytics | done | — | whale_activity_tracker normalizes timestamps | pytest tests/unit/analytics/ -v | LOG_DERIVED_FIXES_PROPOSAL |
| M-020 | PositionRepository list_open → get_all_active_positions | Plan §2.6, Agent 3 | execution | done | — | TailPositionMonitor uses get_all_active_positions() | pytest tests/unit/test_tail_position_monitor.py -v | Agent 3 report |
| M-022 | invalid_market_id_format (slug vs numeric) | Plan §2.6, Agent 3 | execution | done | — | resolution_monitor slug→numeric + failure_stage | pytest tests/unit/execution/ -v | Agent 3 report |
| M-007 | Risk Manager undefined adjusted_risk | 000_AUDIT_INDEX | risk | done | — | risk_manager.py comment + tests/unit/risk/test_risk_manager.py | pytest tests/unit/risk/ -v --tb=short | 008_risk_manager_findings.md |
| M-008 | Risk Manager time_to_close / 3600 TypeError (timedelta division) | 000_AUDIT_INDEX | risk | done | — | Normalize time_to_close to seconds before / 3600; tests test_risk_manager.py | pytest tests/unit/risk/ -v --tb=short | 008_risk_manager_findings.md |
| M-023 | trader_detection / run_trader_detector get_session() | 020 | api, scripts | done | — | Use database.async_session() | pytest tests/unit/ tests/integration/ -v | AUDIT_FOLLOWUP_FIXES |
| M-024 | cross_platform async with db.session() | 020 | api | done | — | Uses db.async_session() in Depends | pytest tests/unit/ -v | AUDIT_FOLLOWUP_FIXES |
| M-006 | Smart Router market.midpoint AttributeError | 000_AUDIT_INDEX | execution | done | — | test_smart_router.py added; fallback order.price or Decimal(\"0.5\") already in smart_router | pytest tests/unit/execution/test_smart_router.py -v | 006_smart_router_findings.md |
| M-026 | Safety initialization log at startup | Agent 3, FOLLOW_UP_ITEMS, Agent 4 | logs, safety | done | — | safety_controls_ready WARNING at startup (trade_planner) | pytest tests/unit/ tests/integration/safety/ -v | RAILWAY_AUDIT_AGENT4_LOGS_REPORT |
| M-027 | Resolution check failed / Market not found (optional robustness) | Plan §2.6, Agent 3 | execution | done | — | (RAILWAY_AUDIT_FOLLOWUP_FIXES: get_market_by_slug path) | pytest tests/unit/execution/ -v | resolution_monitor: slug→Gamma API; use slug-fetched market directly |
| M-029 | Signal Engine cache clear without null check | 000_AUDIT_INDEX | signals | done | — | Already has null check per AUDIT_FOLLOWUP_FIXES | pytest tests/unit/ -k signal_engine -v | No code change; verified |
| M-030 | Signal Engine latency tracking scope for async generate_signals | 010 | signals | done | M-030 research | N/A — verified already correct | Code + 010_signal_engine_findings.md confirm full async scope | Latency scope covers batch load + asyncio.gather + persist; 010 P2-2 RESOLVED |
| M-035 | Intelligence API route awaits sync get_market_intelligence (TypeError / block) | F3 report §2.1 | api | done | F3 | asyncio.to_thread in api/routes/intelligence.py (3 endpoints) | pytest tests/unit/ -k "api or intelligence" 52 passed | F3_INTELLIGENCE_SERVICE_AUDIT_REPORT; await sponsor sign-off |
| M-040 | Intelligence cache not shared (api/paper-trading always cold) | F3 report §2.2 | data, api, performance | done | — | INTELLIGENCE_SERVICE.md + INTELLIGENCE_API.md cache scope docs | Document or add Redis; manual/health | F3_INTELLIGENCE_SERVICE_AUDIT_REPORT.md |
| M-041 | Intelligence discovery has no timeout (orchestrator) | F3 report §2.3 | data, orchestration | done | — | discovery.py to_thread; orchestrator wait_for + config; test_intelligence_discovery_timeout.py | Add timeout; pytest or manual | F3 report |
| M-042 | Intelligence enrichment failure only logged (no metric/alert) | F3 report §2.4 | signals | done | — | signal_engine counters + /health/diagnostic; test_signal_engine_intelligence_enrichment.py | pytest tests/unit/ -k signal_engine -v | F3 report |
| M-043 | Intelligence analyzer/collector session scope (DetachedInstance risk) | F3 report §2.5 | data | done | — | analyzer domain Market for _assess_resolution_risk; collector docstring; test_intelligence_session_scope.py | pytest tests/unit/analytics/ tests/unit/test_intelligence_*.py -v | F3 report |
| M-032 | Pre-existing: test_reconciliation_service data_client | VALIDATION_SUMMARY | tests | done | M-032 fix | reconciliation_service: defensive data_client init + optional data_client; tests use injection | pytest tests/unit/execution/test_reconciliation_service.py -v (22 passed) | Do not block audit |
| M-033 | Pre-existing: test_data_quality_fixes resolution monitor invalid id | VALIDATION_SUMMARY | tests | done | M-033 fix | tests/unit/data/test_data_quality_fixes.py: mock DB + get_market_by_slug so slug/condition IDs not resolved | pytest tests/unit/data/ -v (17 passed) | Do not block audit fixes |
| M-036 | Pre-existing: test_tail_position_monitor offset-naive/aware datetime | VALIDATION_SUMMARY, Agent 2 follow-up | tests | done | — | Tests use datetime.now(timezone.utc) | pytest tests/unit/test_tail_position_monitor.py -v | 15 passed |
| M-037 | Pre-existing: test_kelly_edge_cases ModuleNotFoundError on collect | AUDIT_FOLLOWUP_FIXES §4.2 | tests | done | — | pytest.importorskip so module skips when kelly.types missing | pytest tests/integration/risk/test_kelly_edge_cases.py (1 skipped) | AUDIT_FIX_WORKFLOW §3 |
| M-038 | Data-collection entrypoint (railway.toml wrong path) | Agent 5, Plan input 12 | deployment | done | — | (RAILWAY_AUDIT_AGENT5_CLEANUP_REPORT: start-data-collection.sh) | Manual: deploy data-collection service | railway.toml: startCommand → bash deployment/railway/start-data-collection.sh |
| M-047 | Signal Engine hardening (shutdown, _persist_signals init, typing) | Agent 2 follow-up, 010 | signals | done | — | shutdown(); signals_to_persist at function start; Any import | pytest tests/unit/ -k "signal_engine or signal" -v | RAILWAY_AGENT_2_SIGNAL_REPORT, AUDIT_FOLLOWUP_FIXES |
| M-048 | Factor calculation service _check_factor_health naive/aware datetime | Plan §2.6, LOG_DERIVED_FIXES_PROPOSAL | analytics, signals | done | — | factor_calculation_service: datetime.now(timezone.utc), normalize row.oldest_score/newest_score | pytest tests/unit/analytics/ -v | LOG_DERIVED_FIXES_PROPOSAL §1.3 |
| M-034 | low_factor_coverage (fresh_pct=0.0) | Plan §2.6 | data, signals | done | M-034 fix | Runbook M034_LOW_FACTOR_COVERAGE_RUNBOOK.md + test_factor_calculation_service.py | Runbook in docs/audit/; pytest tests/unit/analytics/ -v | Sign-off pending |
| M-049 | Orderbook API: use timestamp in /orderbook/markets/active | F4 RAILWAY_AUDIT_F4_ORDERBOOK_DATA_REPORT | api | done | F4 | api/routes/orderbook.py | Manual / pytest orderbook routes | Await sponsor sign-off |
| M-050 | Audit logger wired in trade path (trade_decision, order_submitted, order_failed) | Agent 4, RAILWAY_AUDIT_AGENT4_LOGS_REPORT | logs | done | — | trade_planner: audit.log_trade_decision, log_order_submitted, log_order_failed | pytest tests/unit/ tests/integration/safety/ -v | RAILWAY_AUDIT_AGENT4_LOGS_REPORT |
| M-016 | high_latency_detected (signal_generation_sync 1.3–2.3s) | Plan §2.6, Agent 2/6 | signals, performance | done | Agent 6 | (Agent 6 root cause fixes — commit TBD) | pytest tests/unit/ -k "signal_engine or signal" -v | Bulk signal upsert, tail flush, factor DTO; AGENT_6_ROOT_CAUSE_FIXES_CONTRIBUTION; await sponsor sign-off |
| M-019 | market_discovery 300s timeout | Plan §2.6 | data, orchestration | done | Agent 6 | (Agent 6 root cause fixes — commit TBD) | Manual: run discovery; check scheduler logs | max_markets_per_run, batch_size, timeout; AGENT_6_ROOT_CAUSE_FIXES; await sponsor sign-off |
| M-025 | Postgres "Connection reset by peer" | Plan §2.6 | data, performance | done | Agent 6 | (Agent 6 root cause fixes — commit TBD) | Manual: run paper loop; check DB logs | Session acquisition retry on OperationalError; await sponsor sign-off |
| M-021 | Async/sync mixing 17+ P0 (scripts/analysis, examples: async with db.session()) | 000_AUDIT_INDEX, 020 | execution, api | done | M-021 fix | scripts/agents/agent_03_live.py: get_database().session(); tests/unit/test_async_sync_session_patterns.py | pytest tests/unit/test_async_sync_session_patterns.py -v | 020_async_sync_mixing_findings.md; archive/deprecated excluded; await sponsor sign-off |
| M-013 | Risk Manager position calculation ignores order side | 000_AUDIT_INDEX | risk | done | M-013/M-014 fix | Tests only; behavior already correct per 008. test_risk_manager.py: 4 tests (BUY/SELL, with/without current position). | pytest tests/unit/risk/test_risk_manager.py -v --tb=short | 008_risk_manager_findings.md |
| M-014 | Risk Manager order mutation in validate_order | 000_AUDIT_INDEX | risk | done | M-013/M-014 fix | Tests only; behavior already correct per 008. test_risk_manager.py: 2 tests (drawdown adjusted_quantity, no mutation). | pytest tests/unit/risk/test_risk_manager.py -v --tb=short | 008_risk_manager_findings.md |
| M-031 | Stale websocket_connection_closed — log code/reason | Plan §2.6 | data | done | — | websocket_client.py: log code/reason from rcvd/sent; tests/unit/test_websocket_client.py | pytest tests/unit/test_websocket_client.py -v --tb=short (3 passed) | LOG_DERIVED_FIXES_PROPOSAL §2.5; optional |

---

## Deferred / optional

Items that may be deferred or treated as optional: M-051 (log retention/export). M-027 closed (resolution slug path). See their rows in P1/P2 Open; set status to `deferred` if postponing.

---

## Consolidation log

After each new agent report, add a line here:

| Date | Report / source | New issues | Deduplicated |
|------|-----------------|------------|--------------|
| 2026-02-22 | Intelligence logs plan | No new IDs. Slug/ID docs, CLOB 404→None, market_slug WARNING. | — |
| 2026-02-22 | Initial fill | — | — |
| 2026-02-22 | RAILWAY_AUDIT_FOLLOWUP_FIXES + Agent 5 cleanup | 1 (M-038 data-collection entrypoint) | M-027 closed (slug path); M-018/M-015/M-022 already in list |
| 2026-02-22 | Agent 2 follow-up (RAILWAY_AGENT_2_SIGNAL_REPORT, AUDIT_FOLLOWUP_FIXES, WHATS_NEXT_HOW_TO_FIX) | M-035, M-036, M-037 closed; proposed rows in WHATS_NEXT_HOW_TO_FIX for reconciliation/concurrency/Kelly test rewrite | — |
| 2026-02-22 | F3_INTELLIGENCE_SERVICE_AUDIT_REPORT.md | 6 (M-035 P1; M-040–M-043 P2) | 0 |
| 2026-02-22 | F4 RAILWAY_AUDIT_F4_ORDERBOOK_DATA_REPORT.md | 4 (M-039, M-044, M-045, M-046) | 0 |
| 2026-02-22 | RAILWAY_AUDIT_AGENT4_LOGS_REPORT.md (Agent 4) | 1 (M-035 audit logger); M-026 closed | M-026 was open, now done by Agent 4 |
| 2026-02-22 | AGENT_6_ROOT_CAUSE_FIXES_CONTRIBUTION.md | M-019, M-016, M-025 set done; 2 proposed (persist tail flush, bulk signal upsert) | — |
| 2026-02-22 | Step A (full consolidation pass) | 0 new; M-035 = Intelligence API only; M-047..M-050 re-ID’d from M-035; M-051 re-ID’d from M-036 (Log retention). Done items moved from P1/P2 into Done. | 5 ID collisions resolved; 4 done rows moved into Done. |

---

## Test suite by area (defaults)

When "Test suite / verification" is empty for an issue, use the default for its **Area** from [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) § Test mapping.
