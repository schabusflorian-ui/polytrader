# Railway 3rd Party Audit — Agent 3: Trading Engine (Execution and Risk)

**Agent:** Trading engine audit agent  
**Date:** 2026-02-22  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §3 Agent 3  
**Cross-references:** [RAILWAY_VALIDATION_FINDINGS.md](../RAILWAY_VALIDATION_FINDINGS.md), [.cursor/audit/000_AUDIT_INDEX.md](../../.cursor/audit/000_AUDIT_INDEX.md)

**Audit contribution:** Report in `docs/audit/` only; no other agent’s report edited. Issue status and fixes: [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md). Claim → implement → test → set done + Changelog per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2. Do not merge to `main` until sponsor sign-off.

---

## 1. Order lifecycle and where safety checks run

### 1.1 Order lifecycle diagram

```
Signal / TradePlanner
        │
        ▼
┌───────────────────────────────────────────────────────────────────────────┐
│ execution_service.execute_order(order, market, orderbook, current_price)   │
├───────────────────────────────────────────────────────────────────────────┤
│ 1. Latency tracking start (order_execution)                               │
│ 2. Idempotency: original_quantity/price captured before risk adjustment   │
│ 3. SAFETY: risk_validation (RiskEnforcer + optional RiskBudgetManager)     │
│    ├─ equity_lookup (AccountService.get_account)                          │
│    ├─ risk_rules: risk_enforcer.validate_order(...)                       │
│    └─ enhanced_validation: squeeze detection, concentration (if enabled)   │
│    → If not approved: logger.critical + RiskLimitExceededError (BLOCK)    │
│    → If validation exception: fail-closed, raise RiskLimitExceededError   │
│ 4. Optional: adaptive execution (sliced orders for arbitrage strategies)   │
│ 5. _execute_single_order (idempotency check, CLOB or paper)               │
│ 6. Position sync / trade recording                                        │
└───────────────────────────────────────────────────────────────────────────┘
        │
        ▼
CLOB (live) or PaperExecutionService (paper)
```

### 1.2 Where safety checks run

| Location | Component | What runs |
|----------|------------|-----------|
| **execution_service.execute_order** | RiskEnforcer | validate_order (position/drawdown/limits); fail-closed on unexpected exception |
| **execution_service** | Enhanced validation | Squeeze detection, concentration checks (if enable_enhanced_validation) |
| **execution_service** | RiskBudgetManager | Optional per-strategy budget (if set) |
| **Trading loop** | Kill switch / SafetyControls | In-memory; invoked from trading decisions (see RAILWAY_VALIDATION_FINDINGS) |
| **MonitoringTasks** | Drawdown / circuit breaker | check_drawdown_protection_task (scheduler) |
| **MonitoringTasks** | Tail position monitor | check_tail_positions_task (scheduler) |
| **ResolutionMonitor** | Resolution checks | monitor_resolutions (scheduler); no “safety” gate, but settles positions |

Safety state is **in-memory** (kill switch, circuit breaker, rate limiter); no DB persistence. See RAILWAY_VALIDATION_FINDINGS.md for validation status and recommendation for a diagnostic endpoint.

---

## 2. Log-derived issues chased (§2.6)

### 2.1 get_tail_positions_failed — PositionRepository has no `list_open` — FIXED

**Root cause:** `TailPositionMonitorService._get_tail_positions()` called `position_repo.list_open()`. `PositionRepository` only exposes `get_all_active_positions()` (positions with `quantity != 0`), not `list_open`.

**Fix applied:** In `src/polytrader/orchestration/tail_position_monitor.py`, replaced:

- `db_positions = position_repo.list_open()`  
with  
- `db_positions = position_repo.get_all_active_positions()`

**Verification:** `tests/unit/test_tail_position_monitor.py` — 15 tests passed.

---

### 2.2 invalid_market_id_format — slug vs numeric in resolution_monitor — IMPLEMENTED

**Root cause:** `ResolutionMonitor._is_valid_market_id()` rejects any value that contains a hyphen (treated as slug) or starts with `0x` (condition_id). Polymarket Gamma API expects **numeric** market IDs.

**Fix implemented:** Added `_resolve_to_numeric_market_id(market_id)` that (1) returns `market_id` if already valid numeric, (2) if value contains `-`, looks up `MarketRepository.get_by_slug(market_id)` and returns the DB model’s numeric `id`. `check_market_resolution` now uses this effective id for Gamma API and DB, so slugs from callers are resolved instead of rejected.

---

### 2.3 resolution_check_failed — Market not found — IMPLEMENTED

**Root cause (historical):** `resolution_check_failed` is logged when an exception is raised inside `check_market_resolution()` (broad `except Exception` at line 235). “Market not found” can come from:

1. **DB:** `market_repo.get(market_id)` returns `None` (line 206) — we log `market_not_found` and return False (no exception), so this path does **not** by itself cause `resolution_check_failed`.
2. **Gamma API:** `self.gamma_client.get_market(market_id)` or subsequent parsing raises (e.g. 404 or “market not found” response) — that would be caught and logged as `resolution_check_failed`.

So in practice, `resolution_check_failed` with “Market not found” is likely from the **Gamma API** (invalid/numeric ID that doesn’t exist, or transient error). Distinguishing “not in DB” vs “not on Gamma” in logs would help (e.g. log which step failed or add a short reason string).

**Recommendation:**

- In `check_market_resolution`, when catching the broad exception, log a short `failure_stage` (e.g. `"gamma_fetch"`, `"db_lookup"`, `"settlement"`) or include the exception type/message in the existing log so that “Market not found” can be attributed to Gamma vs DB vs settlement.

---

## 3. Findings (bugs, silent failures, async/session issues)

### 3.1 Fixed in this audit

- **PositionRepository.list_open:** See §2.1. Fixed by using `get_all_active_positions()`.

### 3.2 Execution service (from audit index and this pass)

- **Fail-closed for risk validation:** Current code (execution_service.py) raises `RiskLimitExceededError` on unexpected risk validation exceptions (fail-closed). This matches the fix recommended in 001_execution_service_findings.md; no further change needed for that P0.
- **Imports (dt, uuid):** execution_service.py already imports `datetime as dt` and `uuid` in the reviewed region; ensure all code paths that use them are covered (e.g. risk control metadata with `recommend_exit_time`).
- **Paper fallback:** CLOB failure still falls back to paper execution with a warning. RAILWAY_VALIDATION_FINDINGS and audit index recommend making this explicit and configurable (e.g. env flag to disallow paper fallback in production).

### 3.3 Resolution monitor — IMPLEMENTED

- **Slug vs numeric:** Implemented in ResolutionMonitor via `_resolve_to_numeric_market_id()` (§2.2).
- **resolution_check_failed clarity:** Implemented with `failure_stage` in the log (§2.3).

### 3.4 Tail position monitor — IMPLEMENTED

- **Session/blocking:** The sync DB work in `_get_tail_positions()` is now run in a thread pool via `asyncio.to_thread(self._get_tail_positions_sync)` so the event loop is not blocked. A sync helper `_get_tail_positions_sync()` performs the session and position load; the async method delegates to it.

### 3.5 Trading loop and safety visibility

- **Safety initialization:** No evidence in Railway logs that safety controls are initialized or used (see RAILWAY_VALIDATION_FINDINGS). Recommendation below: diagnostic endpoint and minimal production logging.

---

## 4. Recommendations

### 4.1 Safety diagnostic endpoint — ALREADY EXISTS

`GET /api/safety/status` is implemented in `src/polytrader/api/routes/safety_controls.py`. It returns kill switch state, circuit breakers, `trading_halted`, `overall_status`, `warnings`. No auth required. For runbooks see RAILWAY_VALIDATION_FINDINGS.md. Use for runbooks and monitoring.

- **Path:** e.g. `GET /api/safety/status` (or under an existing safety router).
- **Content:** At least: `kill_switch_active`, `circuit_breaker_tripped`, `rate_limiter_in_cooldown`, `timestamp` (UTC). Optionally: high-level config (e.g. max_drawdown_pct, paper_trading) without secrets.
- **Implementation:** Use existing `get_safety_controls()` (or equivalent) and expose the booleans/status already available in code. See RAILWAY_VALIDATION_FINDINGS.md “Option A: Deploy Diagnostic Endpoint”.

### 4.2 Minimal production logging for safety

- Log once at startup when safety controls are initialized (e.g. `safety_controls_initialized` with non-sensitive config flags).
- Ensure critical order-path events are logged with stable keys: e.g. `order_blocked_by_risk_enforcer`, `order_executed`, `risk_validation_error` (already present in execution_service). Keep levels and volume consistent with Railway rate limits (see Agent 4 report).

### 4.3 Resolution monitor — DONE

- Slug→numeric resolution and `failure_stage` in `resolution_check_failed` are implemented (§2.2, §2.3).

### 4.4 Audit index P0/P1 (execution and risk)

- Confirm with sponsor which P0/P1 from `.cursor/audit/000_AUDIT_INDEX.md` are already fixed (execution_service, risk_enforcer, trading_loop, kelly, smart_router, risk_manager) so agents don’t re-audit fixed items.
- Re-run execution/risk unit and integration tests after any further changes.

---

## 5. Deliverables summary

| Deliverable | Status |
|-------------|--------|
| Order lifecycle diagram and where safety checks run | §1 |
| Log-derived issue: get_tail_positions_failed (list_open) | Fixed (§2.1) |
| Log-derived issue: invalid_market_id_format | Implemented (§2.2) |
| Log-derived issue: resolution_check_failed | Implemented (§2.3) |
| Findings (bugs, silent failures, async/session) | §3 |
| Recommendation: safety diagnostic endpoint | §4.1 |
| Recommendation: minimal production logging | §4.2 |

---

**Report produced by Agent 3 (Trading engine).** For consolidated deliverables and master issue list, see the audit plan §5 and Phase 4 handoffs.
