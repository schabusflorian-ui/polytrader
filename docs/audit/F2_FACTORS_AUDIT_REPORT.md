# F2 — Factors: Factor Generation Audit Report

**Agent:** F2 (Factors focused audit)  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §2.6, §4b  
**Date:** 2026-02-22  

This report follows [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2 (audit contribution rules): report in `docs/audit/` under a clear filename; proposed issues for the Master Issue List in §6; no fix implemented by F2 (no claim/done/changelog); do not merge to `main` until the sponsor has signed off.

---

## 1. Current issues list with root causes

### 1.1 low_factor_coverage (fresh_pct=0.0)

**Log:** `analytics.factors.factor_calculation_service` — `low_factor_coverage` when share of rows in `market_factor_scores` with `score_date > NOW() - INTERVAL '2 hours'` is below 80%.

**Root causes (why fresh_pct might be 0%):**

| # | Cause | Where | Mitigation |
|---|--------|--------|------------|
| 1 | **Factor Calculation Service not running or crashing** | Railway `factor-calculation` service; start: `run-migrations.py && start_factor_calculation_service.py` | Confirm service is up; check logs for `factor_calculation_service_started`, `scheduled_job_failed`, `tier1_calculation_error` / `tier2_calculation_error`. |
| 2 | **No markets to compute** | `_get_top_markets` / `_get_all_active_markets` return empty (requires `markets.status == 'open'`, outcomes present) | Depends on **data-collection** or **paper-trading** market discovery to populate `markets` / `outcomes`. If discovery never ran or DB is empty, tier1/tier2 get 0 markets. Service now logs `factor_calculation_no_markets` (tier=tier1|tier2) when empty. |
| 3 | **Tier1/Tier2 jobs failing before write** | Exceptions in `_calculate_tier1_markets` / `_calculate_all_markets` (e.g. in `FactorCalculator.calculate_factors` or `store_factors`) | Check `tier1_factor_calculation_failed`, `tier2_factor_calculation_failed`, and `scheduled_job_failed` (job_id=`factor_calc_tier1` / `factor_calc_tier2`). Common: missing OHLCV/orderbook data, DB errors, timeout. |
| 4 | **DB or timezone mismatch** | Health query uses `NOW() - INTERVAL '2 hours'`; `store_factors` uses `datetime.utcnow()` for `score_date` | If DB/server time is not UTC or is misconfigured, “fresh” count can be wrong. Ensure Postgres and app use UTC. |
| 5 | **Signal engine reading stale or wrong table** | Signal engine only **reads** `market_factor_scores` via `FactorRepository.get_latest_market_factors` (max_age_hours=2.0). It does not write. | If fresh_pct=0, signal_engine either gets no factors (continues without, logs `no_precomputed_factors_continuing_without`) or old factors; problem is upstream (factor-calculation or data-collection). |

### 1.2 factor_enrichment_failed (MarketFactorScoreModel not bound to Session)

**Log:** `signals.polymarket.signal_engine` — "Instance &lt;MarketFactorScoreModel ...&gt; is not bound to a Session".

**Root cause:** ORM model returned by `FactorRepository.get_latest_market_factors()` was used **after** the `with self.database.session() as session` block closed, causing attribute access on a detached instance.

**Status:** **Fixed** in current codebase. In `signal_engine._enrich_context`:
- When using **factor_override**: attributes are read (with try/except); if detached, code falls back to DB path.
- When **querying DB**: all attribute reads from `factor_score_model` are done **inside** the `with self.database.session() as session` block and copied into a `MarketFactors` dataclass; no ORM reference is used after session close.

**Other call sites:** `signal_collector._get_precomputed_whale_factors` already extracts into a dict inside the session and returns the dict (no detached use). `trade_planner` and `market_filter` use `get_latest_market_factors_batch` and should materialize within session before use; spot-check recommended if batch path ever passes ORM objects to signal_engine.

---

## 2. Dependency diagram: data-collection → factor-calculation → paper-trading/signal_engine

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│                    FACTOR PIPELINE DEPENDENCIES                                     │
├──────────────────────────────────────────────────────────────────────────────────┤
│                                                                                     │
│  EXTERNAL / UPSTREAM           DATA-COLLECTION           FACTOR-CALCULATION        │
│  ─────────────────            ────────────────           ───────────────────        │
│  Gamma / CLOB / Data API  ──►  start-data-collection.sh  (markets, outcomes,        │
│  (market discovery,            → start_unified_collection   ohlcv_bars,             │
│   OHLCV, orderbook)            orderbook-collection        orderbook_snapshots     │
│                                (orderbook_snapshots)       via FactorCalculator)   │
│                                       │                            │               │
│                                       ▼                            ▼               │
│                              PostgreSQL / TimescaleDB  ◄──  market_factor_scores   │
│                              (markets, outcomes,              (INSERT/upsert       │
│                               ohlcv_bars,                     tier1 every 15m,    │
│                               orderbook_snapshots)             tier2 every 60m)     │
│                                       │                            │               │
│                                       └────────────┬───────────────┘               │
│                                                    ▼                               │
│  CONSUMERS                    PAPER-TRADING / SIGNAL ENGINE                       │
│  ─────────                    ─────────────────────────────                       │
│  • paper-trading (TradingOrchestrator)                                             │
│  • SignalEngine.generate_signals_sync / generate_signals                           │
│  • TradePlanner (optional factor_cache preload via get_latest_market_factors_batch)│
│  • SignalCollector (_get_precomputed_whale_factors)                                 │
│  • market_filter (precomputed_factors batch)                                        │
│  • API analytics routes, health (factor coverage)                                  │
│                                                                                     │
│  All consumers READ market_factor_scores only; they do not write.                  │
│  If factor-calculation does not write (or writes empty), fresh_pct stays 0.         │
│                                                                                     │
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 FactorCalculationService data dependencies

| Input | Source | Used by |
|-------|--------|--------|
| **markets + outcomes** | `MarketModel` from DB (`status == 'open'`, `volume_24h`, `liquidity`) | `_get_top_markets`, `_get_all_active_markets` |
| **OHLCV bars** | `ohlcv_bars` (data-collection / unified collection) | `FactorCalculator.calculate_factors` → momentum, volatility, price history |
| **Orderbook** | `orderbook_snapshots` / OrderbookAnalyzer, FlowTracker | `orderbook_pressure_factor`, flow-related factors |
| **Whale / trader data** | Whale and smart-money tables | `whale_activity_factor`, `smart_money_factor`, etc. |

If **data-collection** or **market discovery** has not populated markets/outcomes, or OHLCV/orderbook is empty for the chosen markets, factor calculation can return no factors or fail per-market; either way, fewer or no rows are written to `market_factor_scores`, and **fresh_pct** drops.

---

## 3. Tables and code locations

| Component | Table(s) | Key files |
|-----------|----------|-----------|
| **Factor Calculation Service** | Reads: markets, ohlcv_bars, orderbook (via repos/FlowTracker, OrderbookAnalyzer). Writes: market_factor_scores | `factor_calculation_service.py`, `factor_calculator.py` |
| **Factor health check** | market_factor_scores (COUNT, MIN/MAX score_date) | `factor_calculation_service._check_factor_health` |
| **Signal engine factor load** | market_factor_scores (read) | `signal_engine._enrich_context`, `FactorRepository.get_latest_market_factors` |
| **Batch preload** | market_factor_scores (read) | `trade_planner.py` (factor_repo.get_latest_market_factors_batch), `market_filter.py` |

---

## 4. Recommendations

### 4.1 Fixes

- **Session binding (factor_enrichment_failed):** Already fixed; no further code change required for signal_engine. If other callers pass ORM models to `generate_signals_sync(..., factor_override=...)`, ensure they either pass already-materialized dataclasses or that the same “extract inside session” pattern is used.
- **Empty markets:** Already improved with `factor_calculation_no_markets` logging. Ensure **data-collection** and/or **market discovery** run before or in parallel with factor-calculation so that `markets` has open markets with outcomes.

### 4.2 Monitoring and logging

- **Factor service startup:** Confirm one log line per deploy: `factor_calculation_service_started` with `jobs_scheduled=5` (tier1, tier2, aggregate, health, plus listeners).
- **Tier runs:** Use `tier1_calculation_completed` / `tier2_calculation_completed` (market_count, factors_calculated, failed_count, duration_seconds). Alert if `factors_calculated` is 0 for several consecutive runs while `market_count` > 0.
- **Health check:** `low_factor_coverage` is already ERROR; consider a metric (e.g. gauge `factor_fresh_pct`) and alert when &lt; 0.8 for &gt; 1 hour. Optionally log `factor_health_ok` at INFO so operators see normal state.
- **No-markets:** Treat repeated `factor_calculation_no_markets` (tier1/tier2) as a dependency failure (data-collection or discovery); link to Agent 1 runbook.

### 4.3 Operational runbook (summary)

1. **fresh_pct=0.0:**  
   - Check factor-calculation service is running and logs show `factor_calculation_service_started`.  
   - Check for `factor_calculation_no_markets` (if present, fix data-collection / market discovery).  
   - Check for `tier1_calculation_error` / `tier2_calculation_error` and `scheduled_job_failed`; fix underlying DB or data issues.  
   - Verify Postgres and app use UTC for `score_date` and `NOW()`.

2. **factor_enrichment_failed:**  
   - Should be resolved by current signal_engine fix. If it reappears, verify no code path passes a detached `MarketFactorScoreModel` into `_enrich_context` or uses a model after session close.

3. **Signal quality:**  
   - When fresh_pct is low, strategies may receive no or stale factors; signal_engine continues without factors and logs `no_precomputed_factors_continuing_without`. Improving factor coverage (above) directly improves signal quality.

---

## 5. Summary

| Deliverable | Status |
|-------------|--------|
| Current issues list with root causes | §1 (low_factor_coverage, factor_enrichment_failed) |
| Dependency diagram (data-collection → factor-calculation → paper-trading/signal_engine) | §2 |
| Tables and code locations | §3 |
| Recommendations (fixes, monitoring, logging) | §4 |

**Cross-references:**  
- Plan §2.6: [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md)  
- Agent 2 (Signals): [RAILWAY_AGENT_2_SIGNAL_REPORT.md](RAILWAY_AGENT_2_SIGNAL_REPORT.md)  
- Agent 1 (Data/DB): [AGENT_1_DATA_DB_REPORT.md](AGENT_1_DATA_DB_REPORT.md)  
- Repo: `analytics/factors/factor_calculation_service.py`, `factor_calculator.py`, `signals/polymarket/signal_engine.py`, `scripts/core/start/start_factor_calculation_service.py`, `railway.toml` (factor-calculation service).

---

## 6. Proposed issues for Master Issue List

*(A consolidator or human will merge these into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) and update the Consolidation log. Existing list already has **M-034** for low_factor_coverage and **M-015** done for factor_enrichment_failed.)*

| Title | Area | Priority | Suggested test suite / verification | Notes |
|-------|------|----------|-------------------------------------|-------|
| Factor coverage: add gauge metric `factor_fresh_pct` and optional alert when &lt; 0.8 | analytics, observability | P2 | Manual or health endpoint check; ensure factor_health_check logs | F2 §4.2; supports runbook for M-034 |
| Factor batch callers: verify trade_planner / market_filter materialize factor ORM inside session | signals | P2 / optional | pytest tests/unit/ -k "signal_engine or trade_planner or market_filter" -v; code review | F2 §1.2; spot-check to avoid future detached-instance errors |
