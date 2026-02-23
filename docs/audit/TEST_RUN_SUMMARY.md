# Test run summary (full suite plan)

**Purpose:** Record results of phased test runs per [.cursor/plans full_test_suite_run_plan]. Run script: [scripts/run_full_tests.sh](../../scripts/run_full_tests.sh).

---

## Phase 1 — Unit tests (not kelly)

**Command:** `python3 -m pytest tests/unit/ -v --tb=short -m "not kelly" --no-cov`

| Result | Count |
|--------|--------|
| Passed | 1622 |
| Failed | 18 |
| Skipped | 25 |
| Errors | 2 |
| Deselected (kelly) | 204 |
| xfailed | 28 |
| xpassed | 4 |
| **Total collected** | **~1895** |

**Failures (documented):**

| Test / file | Failure | Note |
|-------------|---------|------|
| tests/unit/data/test_data_quality_fixes.py (2 tests) | AssertionError (resolution monitor invalid id; mock called with '64') | M-033 pre-existing; see AUDIT_FIX_WORKFLOW §3 |
| tests/unit/test_pipeline_monitor.py (13 tests) | RuntimeError: There is no current event loop in thread 'MainThread' | Async tests need event loop; fixture or pytest-asyncio mode |
| tests/unit/test_trader_detection_routes.py (2 tests) | RuntimeError: There is no current event loop in thread 'MainThread' | Same |
| tests/unit/test_position_concurrency.py (2 tests) | sqlalchemy.exc.ObjectNotExecutableError (raw SQL string passed to execute) | Test uses raw SQL; needs text() or proper statement |

**Recommendation:** For a green Phase 1 run, use `--exclude-known` (ignores test_data_quality_fixes.py). Pipeline monitor and trader_detection need async event loop in test setup; position_concurrency needs SQLAlchemy text().

---

## Phase 2 — Integration tests

**Command:** `python3 -m pytest tests/integration/ -v --tb=short -m "not kelly"`

| Result | Count |
|--------|--------|
| Passed | 220 |
| Failed | 37 |
| Skipped | 16 |
| Errors | 92 |
| xfailed | 2 |
| xpassed | 4 |

**Notes:** Many errors are DB/schema: `account_transactions` relation missing (trade_lifecycle), ARRAY/JSONB with SQLite (trade_planner_integration, trade_planning). Run with PostgreSQL and migrations for full integration pass.

**Critical subset (trade execution, lifecycle, risk enforcement):** 3 passed, 7 failed, 10 errors (same account_transactions / DB setup).

---

## Phase 3 — Validation, agents, strategies

**Command:** `python3 -m pytest tests/validation/ tests/agents/ tests/strategies/ -v --tb=short`

| Result | Count |
|--------|--------|
| Passed | 174 |
| Failed | 14 |
| Skipped | 15 |
| Errors | 6 |
| xfailed | 16 |
| xpassed | 1 |

**Failures:** bundle_claude (KeyError strategies_to_run), phase1_trade_outcome (offset-naive/aware datetime), state_manager (can't adapt dict for JSONB), agent_05 metadata assertion, deployment_gatekeeper (unexpected keyword avg_trade_duration_hours).

---

## Critical-path subset (audit validation)

| Area | Result |
|------|--------|
| Execution + risk (unit) | **418 passed**, 2 xfailed |
| Signals (unit) | **179 passed**, 3 xfailed |
| API / intelligence (unit) | **59 passed**, 1 xfailed |
| Data / pipeline | Run separately; test_pipeline_monitor needs event loop (see Phase 1). |
| Safety / pre-trade | Run via `pytest tests/unit/ tests/integration/safety/` (subset of unit + safety). |

Critical-path **unit** tests for execution, risk, signals, and API/intelligence all passed (with expected xfails).

---

## Last run

- **Phase 1:** 1622 passed, 18 failed, 25 skipped, 2 errors.
- **Phase 2:** 220 passed, 37 failed, 92 errors (DB/schema); critical subset 3 passed, 7 failed, 10 errors.
- **Phase 3:** 174 passed, 14 failed, 6 errors.
- **Critical-path (unit):** execution+risk 418 passed; signals 179 passed; api/intelligence 59 passed.
