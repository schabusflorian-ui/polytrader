# What’s Next — How to Fix (Prioritized)

**Last updated:** 2026-02-22  
**Context:** After Railway audit and signal-engine root-cause fixes. Use with [AUDIT_FOLLOWUP_FIXES.md](AUDIT_FOLLOWUP_FIXES.md).

---

## 1. Done this round

- **Signal engine:** factor_enrichment_failed (root cause), shutdown(), _persist_signals, typing.
- **Tests:** Tail position monitor tests use timezone-aware datetimes; Kelly edge-case integration test skips cleanly when `kelly.types` is missing.

---

## 2. Fix list (priority order)

### P1 — Unblock test suite and production path

| # | What | Where | How |
|---|------|--------|-----|
| 1 | **Reconciliation unit tests failing** | `tests/unit/execution/test_reconciliation_service.py` | Tests expect certain mock behavior (total_positions, mismatch_count, kill_switch). Align mocks with current `BrokerReconciliationService` (or mark as integration-only and run with real DB). |
| 2 | **Position concurrency test errors** | `tests/unit/test_position_concurrency.py` | Error: “Not an executable object” for raw SQL string. Use `text(...)` and `session.execute(text(...))` (or equivalent) so SQLAlchemy treats it as executable. |
| 3 | **Kelly integration test** | `tests/integration/risk/test_kelly_edge_cases.py` | Currently skipped (no `kelly.types`). **Option A:** Add `src/polytrader/risk/polymarket/kelly/types.py` defining `KellyInput`, `DrawdownState`, `MarketRegime` and a thin adapter to current engine. **Option B:** Rewrite tests to use `BetSizingRequest` / `BetSizingResult` and `kelly.config.KellyConfig` (current API). |

### P2 — Audit index P0 (when touching those modules)

| # | What | Finding / file | How |
|---|------|-----------------|-----|
| 4 | **Kelly engine undefined variables** | 004_kelly_engine_findings.md | Grep for NameError risks (e.g. undefined names in conditionals); fix or guard. |
| 5 | **Smart Router `market.midpoint`** | 006_smart_router_findings.md | Use the attribute that actually exists (e.g. from orderbook or outcome) or add a small `midpoint` helper; fix call sites. |
| 6 | **Risk Manager `adjusted_risk` / `time_to_close`** | 008_risk_manager_findings.md | Define or compute `adjusted_risk`; fix `time_to_close / 3600` (ensure it’s a numeric type or use `.total_seconds() / 3600` for timedelta). |

### P3 — Observability and ops

| # | What | Where | How |
|---|------|--------|-----|
| 7 | **Resolution monitor slug vs numeric ID** | Agent 3 report | If callers can pass slug: resolve slug → numeric id (e.g. `MarketRepository.get_by_slug`) and use numeric id for Gamma API and DB. |
| 8 | **resolution_check_failed “Market not found”** | resolution_monitor | In the broad except, log a short `failure_stage` (e.g. `gamma_fetch`, `db_lookup`, `settlement`) or exception type so logs distinguish Gamma vs DB vs settlement. |
| 9 | **Low factor coverage (fresh_pct=0.0)** | factor_calculation_service | Ensure factor-calculation jobs and DB are healthy; align with Agent 1 (data flows). |
| 10 | **market_discovery 300s timeout** | scheduler / trading_loop | Increase timeout for discovery-only runs, or make discovery incremental/paginated; add duration metric. |
| 11 | **Postgres “Connection reset by peer”** | DB / pool | Review pool size, idle timeout, `pool_pre_ping`; use internal URL from Railway. |

### P4 — Lower priority

| # | What | How |
|---|------|-----|
| 12 | **Scripts/examples async session** | Replace `async with db.session()` with `async with db.async_session()` in `scripts/analysis/`, `examples/` where used. |
| 13 | **Logs and retention** | Apply Agent 4 report: safety/trading events, levels, retention. |

---

## 3. How to run checks after fixes

```bash
# Unit tests (signals + tail)
pytest tests/unit/ -k "signal_engine or signal or tail_position" -v --tb=short --no-cov

# Reconciliation (after fixing mocks)
pytest tests/unit/execution/test_reconciliation_service.py -v --tb=short

# Position concurrency (after fixing SQL execution)
pytest tests/unit/test_position_concurrency.py -v --tb=short

# Kelly (after adding types or rewriting tests)
pytest tests/integration/risk/test_kelly_edge_cases.py -v --tb=short

# Full unit (see remaining failures)
pytest tests/unit/ -v --tb=no --no-cov
```

---

## 4. References

- [AUDIT_FOLLOWUP_FIXES.md](AUDIT_FOLLOWUP_FIXES.md) — what’s fixed, what’s left
- [.cursor/audit/000_AUDIT_INDEX.md](../.cursor/audit/000_AUDIT_INDEX.md) — P0/P1/P2 list
- [.cursor/audit/004_kelly_engine_findings.md](../.cursor/audit/004_kelly_engine_findings.md), 006, 008 — execution/risk fixes
- [RAILWAY_AGENT_2_SIGNAL_REPORT.md](RAILWAY_AGENT_2_SIGNAL_REPORT.md), [RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md](RAILWAY_AUDIT_AGENT_3_TRADING_ENGINE_REPORT.md)
