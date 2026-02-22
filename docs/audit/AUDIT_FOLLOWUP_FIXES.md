# Audit Follow-Up — Fixes Applied and Remaining

**Date:** 2026-02-22  
**Context:** Railway 3rd Party Audit (Agents 1–6) and .cursor/audit index P0/P1/P2.

**Contribution rules:** Issue status, claim, and fix closure live in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md). See [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2 for report location, proposing issues, and sign-off. No merge to `main` until sponsor sign-off.

---

## 1. Fixes applied (this session and prior)

### 1.1 Signal generation (Agent 2 scope)

| Fix | File | Description |
|-----|------|-------------|
| **factor_enrichment_failed** | `signals/polymarket/signal_engine.py` | `MarketFactorScoreModel` was used after DB session closed → "not bound to a Session". Factor data is now materialized inside the session (or from override) into `MarketFactors` / `factor_score_date` so no detached ORM reference is used. |
| **SignalEngine.shutdown()** | `signals/polymarket/signal_engine.py` | Added explicit `shutdown(wait=True)` for executor cleanup; documented. `__del__` kept as fallback with try/except to avoid raising during interpreter shutdown. |
| **_persist_signals** | `signals/polymarket/signal_engine.py` | `signals_to_persist` initialized at function start so except block always has a defined variable; removed `'signals_to_persist' in locals()`. |
| **typing** | `signals/polymarket/signal_engine.py` | Added `Any` to imports for `factor_cache` type hint. |

### 1.2 Already fixed (verified in codebase)

| Item | Status |
|------|--------|
| **Execution service** | `dt`, `uuid` imports present; risk validation is fail-closed (raises `RiskLimitExceededError` on unexpected exception). |
| **Trading loop** | Single `with self.database.session()` at line 575 (sync); no `async with self.database.session()` in current file (file shortened since audit). |
| **trader_detection / run_trader_detector** | Use `database.async_session()`, not `get_session()`. |
| **cross_platform** | Uses `db.async_session()` in Depends. |
| **clear_cache** | Null check `if self._cache` already present. |
| **TailPositionMonitor** | Uses `get_all_active_positions()` (Agent 3 report). |

---

## 2. Remaining items (by priority)

### 2.1 From audit index / findings (not yet fixed in code)

- **Execution / risk (Agent 3):** Kelly undefined variables, Smart Router `market.midpoint`, Risk Manager `adjusted_risk` / `time_to_close` division — see 004, 006, 008. Fix when touching those files.
- **Resolution monitor:** `invalid_market_id_format` (slug vs numeric), `resolution_check_failed` — recommendations in Agent 3 report; optional robustness (e.g. resolve slug to id).
- **Async/sync (020):** Scripts in `scripts/analysis/` and `examples/` may still use `async with db.session()`; lower priority if dev-only.
- **Signal engine (010) P2-2:** Latency scope for async `generate_signals` — current code has the full flow (batch load + gather + persist) inside `measure("signal_generation")`; confirm and close if already correct.

### 2.2 From Agent 6 / performance

- **signal_generation_sync 1.3–2.3s:** Trade_planner already preloads factors and passes `factor_cache`; ensure factor-calculation service is healthy so `low_factor_coverage` (fresh_pct) improves (coordinate with Agent 1).
- **market_discovery 300s timeout:** Scheduler/timeout or incremental discovery (Agent 1 / orchestration).
- **Postgres connection reset:** Pool sizing, `pool_pre_ping`, internal URL (Agent 1).

### 2.3 Logs and observability (Agent 4)

- Safety/trading events in logs; levels and retention per report.

---

## 3. Compatibility and integration

- **Factor cache:** Callers (trade_planner, backtest) that pass `factor_cache` or preloaded factors: signal_engine now handles both DB-fetched and override models by copying attributes into `MarketFactors`; expunged/detached models from batch preload are safe.
- **Latency:** No change to public API of SignalEngine; `shutdown()` is additive.
- **Tests:** Run `pytest tests/unit/ -k "signal" -v` and integration tests after pulls.

---

## 4. Test and validation status

### 4.1 Changes made in this audit (signal_engine)

- **Validated:** Unit tests covering signals/signal_engine pass (176+ tests with `-k "signal_engine or signal"`).
- **Scope:** No changes were made to execution_service, reconciliation, tail_position_monitor, or risk/kelly in this follow-up.

### 4.2 Pre-existing test issues (not caused by audit fixes)

- **Unit:** Some failures in `test_reconciliation_service.py`, `test_tail_position_monitor.py` (offset-naive vs offset-aware datetime), `test_position_concurrency.py` (SQL execution). Fix when touching those components.
- **Integration:** Collection error in `test_kelly_edge_cases.py` (missing `polytrader.risk.polymarket.kelly.types`); many integration tests need Postgres schema (e.g. `account_transactions`) or fail on SQLite (ARRAY type). Run integration tests with proper DB/schema.

### 4.3 Verification commands

```bash
# Signal / engine (validates audit changes)
pytest tests/unit/ -k "signal_engine or signal" -v --tb=short --no-cov

# Full unit (includes pre-existing failures in other modules)
pytest tests/unit/ -v --tb=no --no-cov

# Integration (requires DB/schema; exclude broken kelly test)
pytest tests/integration/ --ignore=tests/integration/risk/test_kelly_edge_cases.py -v --tb=short
```

---

## 5. References

- [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md)
- [RAILWAY_AGENT_2_SIGNAL_REPORT.md](RAILWAY_AGENT_2_SIGNAL_REPORT.md)
- [.cursor/audit/000_AUDIT_INDEX.md](../.cursor/audit/000_AUDIT_INDEX.md)
- [.cursor/audit/010_signal_engine_findings.md](../.cursor/audit/010_signal_engine_findings.md)
- [.cursor/audit/020_async_sync_mixing_findings.md](../.cursor/audit/020_async_sync_mixing_findings.md)
