# Audit sign-off queue (Step C)

**Owner:** Audit backlog owner. Updated 2026-02-22.

**Purpose:** Work through every "done" fix that is not yet signed off and merged. For each: confirm PR + tests, add a Changelog sign-off line in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md), then merge to `main`.

**Remaining:** **8 items** awaiting sign-off (see table below). After these are signed off and merged, the only **open** fix work is **M-028** (execution paper fallback). See [AUDIT_PRIORITIZED_BACKLOG.md](AUDIT_PRIORITIZED_BACKLOG.md).

**Rule:** No merge to `main` without sponsor sign-off. After you sign off, add a line to the Master Issue List **Changelog**:  
`| YYYY-MM-DD | M-0XX signed off by Your Name | Short note, e.g. Merged to main. |`

---

## Optional: validate root cause and tests (before sign-off)

To confirm each fix is a **root cause** fix (not a band-aid) and that **unit and E2E tests** have been run:

1. **Criteria:** See [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md) — root cause vs symptom, unit tests, E2E/smoke.
2. **Option A — Human:** For each fix, check the code and the test run (or CI); run one E2E/smoke if needed (e.g. one trading loop cycle, one discovery run, one API call).
3. **Option B — Reviewer agent:** Run another agent with the **validation reviewer prompt** in [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md) §3. It will produce **docs/audit/AUDIT_FIX_VALIDATION_REPORT.md** (per-fix: root cause? tests? E2E? recommendation). Sponsor then uses the report to decide sign-off or revisit.

After validation (or if you skip it), proceed to the sign-off checklist below.

---

## Awaiting sign-off (fix in branch/PR)

These are marked "done" in the list but explicitly "await sponsor sign-off" or have Fix PR/commit TBD. Review, then sign off and merge.

| ID    | Title | Fix location / PR | Test suite | Sign-off |
|-------|-------|-------------------|------------|----------|
| M-016 | high_latency_detected — bulk signal upsert, tail flush, factor DTO | Agent 6 root cause fixes (commit TBD) | pytest tests/unit/ -k "signal_engine or signal" -v | [ ] Reviewed & merged. Changelog: M-016 signed off by _____ on _____. |
| M-019 | market_discovery 300s timeout — max_markets_per_run, batch_size, timeout | Agent 6 root cause fixes (commit TBD) | Manual: run discovery; check scheduler logs | [ ] Reviewed & merged. Changelog: M-019 signed off by _____ on _____. |
| M-025 | Postgres connection reset — session acquisition retry on OperationalError | Agent 6 root cause fixes (commit TBD) | Manual: run paper loop; check DB logs | [ ] Reviewed & merged. Changelog: M-025 signed off by _____ on _____. |
| M-035 | Intelligence API: asyncio.to_thread in 3 routes | api/routes/intelligence.py (F3 fix) | pytest tests/unit/ -k "api or intelligence" 52 passed | [ ] Reviewed & merged. Changelog: M-035 signed off by _____ on _____. |
| M-049 | Orderbook API: use timestamp in /orderbook/markets/active | api/routes/orderbook.py (F4 fix) | Manual / pytest orderbook routes | [ ] Reviewed & merged. Changelog: M-049 signed off by _____ on _____. |
| M-021 | Async/sync mixing (17+ P0) — agent_03_live + regression tests | scripts/agents/agent_03_live.py, tests/unit/test_async_sync_session_patterns.py | pytest tests/unit/test_async_sync_session_patterns.py -v; full suite 2058 passed | [ ] Reviewed & merged. Changelog: M-021 signed off by _____ on _____. |
| M-009 | Risk Enforcer SELL + position tests (logic already correct) | tests/unit/risk/test_risk_enforcer.py | pytest tests/unit/risk/ tests/integration/test_risk_enforcement.py 339 passed | [ ] Reviewed & merged. Changelog: M-009 signed off by _____ on _____. |
| M-010 | Risk Enforcer drawdown exception test (block-on-exception already in code) | tests/unit/risk/test_risk_enforcer.py | pytest tests/unit/risk/ tests/integration/test_risk_enforcement.py 339 passed | [ ] Reviewed & merged. Changelog: M-010 signed off by _____ on _____. |

---

## Already merged / no PR (verify and mark signed off)

These are "done" with fixes that may already be on `main` (verified in codebase or from earlier commits). If the code is already on `main` and you’re satisfied, add a Changelog line to record sign-off so the queue is complete.

| ID    | Title | Note |
|-------|-------|------|
| M-001 … M-004, M-015, M-018, M-020, M-022 … M-024, M-026, M-027, M-029, M-036, M-037, M-038, M-047, M-048, M-050 | Various (execution, signals, tests, deployment, audit logger, etc.) | If already on main and verified, add one Changelog line per batch if you want: e.g. "M-001 through M-024 signed off by _____ on _____ (already on main)." Optional; only needed if you want a full audit trail. |

---

## How to sign off (per issue)

1. **Locate the fix:** Branch, PR, or commit (see Fix PR/commit in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) Done section).
2. **Validate (recommended):** (a) Fix addresses root cause (not just symptom) — see [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md); (b) prescribed test suite run and passed (or skip documented); (c) E2E/smoke done or gap documented. Optionally run the reviewer agent (§ Optional: validate root cause and tests) to get a validation report.
3. **Confirm:** (a) Code change matches the issue, (b) validation satisfied (see step 2), (c) you’re happy to merge.
4. **Changelog:** In MASTER_ISSUE_LIST.md, Changelog table, add a new row:  
   `| YYYY-MM-DD | M-0XX signed off by Your Name | Merged to main. |`  
   (or a short note).
5. **Merge:** Merge the PR to `main` (or confirm it’s already merged).
6. **Check off** the row above in this queue.

---

## When the queue is done

When every "Awaiting sign-off" row is checked and Changelog lines are added, Step C is complete. Move on to Step B (executive summary) and Step D (prioritized backlog for remaining P0/P1).
