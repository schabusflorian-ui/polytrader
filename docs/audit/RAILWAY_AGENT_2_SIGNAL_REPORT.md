# Railway 3rd Party Audit — Agent 2: Signal Generation Report

**Agent:** Signal & strategy audit  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §3 Agent 2  
**Date:** 2026-02-22  

---

## 1. Signal pipeline diagram and failure points

### 1.1 High-level pipeline

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           SIGNAL GENERATION PIPELINE                              │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                   │
│  DATA SOURCES              SIGNAL ENGINE              CONSUMERS                    │
│  ────────────              ─────────────              ─────────                    │
│                                                                                   │
│  • Market/OHLCV     ──┐                                                           │
│  • Orderbook        ──┼──►  SignalEngine ──► StrategyResult[]                     │
│  • Factors (DB)     ──┤     • generate_signals (async, batch)                      │
│  • Intelligence     ──┘     • generate_signals_sync (sync, loop)  ──► TradePlanner │
│                                    │                              ► Backtest     │
│                                    │                              ► API /tests  │
│                                    ▼                                 ► SignalToOrderPipeline
│                            _enrich_context()                                      │
│                            _generate_signal_sync()                               │
│                                    │                                              │
│  UNIFIED PATH (optional)           │                                              │
│  SignalCollector ──► SignalFusionEngine ──► SignalAdapter ──► (same consumers)   │
│  (whale, orderbook, intelligence, strategy_signals, momentum, fresh_wallet)      │
│                                                                                   │
│  HOT PATHS                                                                        │
│  • orchestration/hot_paths/signal_pipeline.py  → TradePlanner → generate_signals_sync
│  • orchestration/hot_paths/arbitrage_handler.py → RealtimeArbitrageDetector       │
│  • trade_planner.py                             → SignalEngine + IntegratedStrategyEvaluator
│  • signal_to_order.py                           → IntegratedStrategyEvaluator     │
│                                                                                   │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Main failure points (log-derived §2.6)

| Issue | Location | Root cause | Status |
|-------|----------|------------|--------|
| **factor_enrichment_failed** | `signals.polymarket.signal_engine._enrich_context` | `MarketFactorScoreModel` was used **after** the DB session closed → "Instance ... is not bound to a Session". | **Fixed** in this audit: factor data is now extracted inside the session (or from override) into `MarketFactors` so no detached ORM reference is used. |
| **high_latency_detected** (signal_generation_sync 1.3s–2.3s) | `signal_engine.generate_signals_sync` wrapped by `latency_tracker.measure("signal_generation_sync")` | Sync path does a double loop (markets × strategies) and per-market `_enrich_context` can hit DB when `factor_cache` is not provided; plus `_get_market_data`/`_load_market_data` and persistence. | **Finding:** see §2 (blocking calls, no batch factor preload on sync path). |
| **low_factor_coverage** (fresh_pct=0.0) | `analytics.factors.factor_calculation_service` | Factor Calculation Service is not producing enough fresh factors; health check logs when fresh_pct &lt; 0.8. | **Shared with Agent 1:** upstream data/factor pipeline; signal engine consumes whatever factors exist. |

---

## 2. Findings

### 2.1 Bugs and correctness

- **P0 (fixed): factor_enrichment_failed — Session binding**  
  - **Where:** `signal_engine._enrich_context`.  
  - **What:** When factors were loaded with `with self.database.session() as session: ... get_latest_market_factors(...)`, the returned `MarketFactorScoreModel` was then used **outside** the block (e.g. `factor_score_model.liquidity_factor`, `factor_score_model.score_date`). After the session closes, the instance is detached and attribute access can raise "Instance ... is not bound to a Session".  
  - **Fix applied:** All attribute reads from the ORM model are done **inside** the session block and copied into a `MarketFactors` (and optional `factor_score_date`). For the `factor_override` path, the same conversion is done immediately so we never hold a detached ORM reference.

- **P2 (existing): clear_cache null check**  
  - Already present in codebase: `clear_cache()` checks `if self._cache` before calling `clear()` (see `.cursor/audit/010_signal_engine_findings.md` P2-1).

- **P2 (existing): Latency scope for async path**  
  - In `generate_signals`, the `measure("signal_generation")` context exits before `asyncio.gather` and the rest of the work (see 010_signal_engine_findings.md P2-2). So the tracked latency does not include the full async signal generation. Recommendation: extend the context to cover the full async flow.

### 2.2 Cache and blocking

- **Sync path and factor_cache:**  
  `generate_signals_sync` accepts an optional `factor_cache: dict[market_id -> MarketFactorScoreModel]`. When provided (e.g. backtest, or if trade_planner preloads), per-market factor DB calls are skipped. When **not** provided, each market pays a DB round-trip in `_enrich_context`, which contributes to 1.3s–2.3s for `signal_generation_sync`.

- **Blocking on hot path:**  
  `generate_signals_sync` is fully synchronous: loop over markets/strategies, `_get_market_data` / `_load_market_data` (DB), `_enrich_context` (DB when no factor_cache), `strategy.analyze()`, then `_persist_results` / `_persist_signals` (DB). No batching of factor loads on the sync path.

- **SignalCollector:**  
  Correctly uses pre-computed factors in `_get_precomputed_whale_factors` and extracts attributes inside the session (or via `asyncio.to_thread` with a sync session) into a dict before the session closes, avoiding detached instance errors.

### 2.3 Strategy registration and key files

- **Strategy entrypoints:**  
  Strategies are run via `SignalEngine.generate_signals` / `generate_signals_sync`; strategy lists come from callers (e.g. TradePlanner, backtest, API).  
- **IntegratedStrategyEvaluator** (`signals/polymarket/integrated_strategy_evaluator.py`): used by trade_planner, backtest, signal_to_order; combines strategy results and resolution path.  
- **RealtimeArbitrageDetector** (`signals/polymarket/realtime_arbitrage_detector.py`): WebSocket-driven, separate from the batch signal loop; has E2E latency tracking.  
- **Hot paths:** `orchestration/hot_paths/signal_pipeline.py` (generate_signals_and_execute → TradePlanner), `arbitrage_handler.py` (arbitrage detector).

### 2.4 low_factor_coverage (fresh_pct=0.0)

- Logged by `factor_calculation_service` when the share of “fresh” factor rows is below threshold (e.g. 0.8).  
- Signal engine does not calculate factors; it only reads pre-computed factors. So **low_factor_coverage** is an input/data issue: Factor Calculation Service or ingestion (Agent 1) and possibly scheduling (e.g. market_discovery timeout) need to be addressed so that fresh factors exist. Agent 2 scope: document dependency and that strategies may see no factors when fresh_pct is 0.

---

## 3. Recommendations

### 3.1 Logging and metrics

- **Structured events:** Ensure at least one log line per signal run with: `operation=signal_generation_sync` (or `signal_generation`), `market_count`, `strategy_count`, `latency_ms`, and on failure `factor_enrichment_failed` / `signal_generation_failed` with `market_id` and `error`.  
- **high_latency_detected:** Already emitted by `core.latency_tracker` when operation &gt; 1s; keep and optionally add a metric (e.g. histogram for `signal_generation_sync` latency).  
- **Factor path:** Log whether factors came from `factor_cache` / `factor_override` vs DB (e.g. `factor_source=preloaded|db`) at debug/sampled level to diagnose factor_enrichment and latency.

### 3.2 Latency and performance

- **Sync path:** Where possible, preload factors for the current market set into `factor_cache` before calling `generate_signals_sync` (e.g. in TradePlanner or orchestration) to avoid N per-market factor queries.  
- **Async path:** Extend the `measure("signal_generation")` context to cover the full flow including `asyncio.gather` and result processing so reported latency matches user-facing signal generation time.  
- **Agent 6:** Hand off latency breakdown (DB vs strategy vs persistence) and cache usage for cross-cutting performance and cost recommendations.

### 3.3 Cleanup and hygiene

- **P3 (010):** Add an explicit `shutdown()` (or `close()`) for `SignalEngine` and document that callers should use it instead of relying on `__del__` for executor cleanup.  
- **P3 (010):** In `_persist_signals`, consider initializing `signals_to_persist` at the start of the function so the except block does not depend on `'signals_to_persist' in locals()`.

---

## 4. Summary

| Deliverable | Status |
|-------------|--------|
| Signal pipeline diagram and failure points | §1 |
| Findings: bugs, cache misuse, blocking | §2 |
| Recommendations: logging, metrics, cleanup | §3 |

**Code change in this audit:**  
- **signal_engine._enrich_context:** Factor data is now materialized inside the DB session (or from override) into `MarketFactors` and optional `factor_score_date`, so `MarketFactorScoreModel` is never used after session close. This removes the production error underlying **factor_enrichment_failed**.

**Cross-references:**  
- Plan: [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md)  
- Log-derived issues: plan §2.6  
- Audit index (signals P2): [.cursor/audit/000_AUDIT_INDEX.md](../.cursor/audit/000_AUDIT_INDEX.md), [010_signal_engine_findings.md](../.cursor/audit/010_signal_engine_findings.md)  
- Docs: [UNIFIED_SIGNALS_INTEGRATION.md](../UNIFIED_SIGNALS_INTEGRATION.md), [STRATEGY_FRAMEWORK_API.md](../STRATEGY_FRAMEWORK_API.md), [FACTOR_BASED_STRATEGIES.md](../FACTOR_BASED_STRATEGIES.md)

---

## 5. Proposed for Master Issue List

*Per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2: propose rows for a consolidator to merge into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).*

| Title | Area | Priority | Suggested test suite |
|-------|------|----------|----------------------|
| Pre-existing: test_reconciliation_service — align mocks with BrokerReconciliationService | tests | P2 | pytest tests/unit/execution/test_reconciliation_service.py -v |
| Pre-existing: test_position_concurrency — raw SQL not executable (use text()/session.execute) | tests | P2 | pytest tests/unit/test_position_concurrency.py -v |
| Kelly integration test — add kelly/types.py or rewrite tests to BetSizingRequest API | tests, risk | P2 | pytest tests/integration/risk/test_kelly_edge_cases.py -v |

Full list of remaining fixes and how-to: [WHATS_NEXT_HOW_TO_FIX.md](WHATS_NEXT_HOW_TO_FIX.md).

---

## 6. Sign-off

**Sign-off:** This report and the fixes (M-015, M-035, M-036, M-037) have **not** been merged to `main`. Do not merge until the sponsor has signed off per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3 (Changelog sign-off or PR approval).
