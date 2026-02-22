# Audit fix workflow

**Purpose:** Process for claiming, implementing, testing, and closing audit issues so multiple agents and implementers avoid overlaps and align on testing. The single source of truth for issue status is [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

---

## 1. Fix workflow (claim → implement → test → close)

1. **Pick an issue** from the [Master Issue List](MASTER_ISSUE_LIST.md) (filter by `status = open` and priority).

2. **Check overlaps:** Read "Notes" and "Area"; if it touches the same file/component as another issue with status `claimed` or `in_progress`, either wait for that to finish or agree handoff (and note in both rows).

3. **Claim:** In the Master Issue List, set `status = claimed`, `owner = <you or your agent>`. Optionally set `status = in_progress` when you start coding. Avoid leaving "claimed" for long without progress; reclaim if abandoned.

4. **Implement** the fix (branch, code, commit). Prefer one commit per issue (or one PR per issue) so "Fix PR/commit" points to one place.

5. **Run the prescribed test suite** from the issue row’s "Test suite / verification" column. If none is listed, use the **default for the issue’s Area** from the table below. If the suite fails for an unrelated reason, note it in the issue row and still mark done if the fix is correct; add a "Follow-up: fix flaky test X" row to the Master Issue List.

6. **Close:** In the Master Issue List, set `status = done`, fill "Fix PR/commit" (e.g. commit hash or PR link). Optionally add one line to the list’s Changelog.

7. **Regression:** If there was no test and the fix was subtle, add a "Follow-up: add regression test for M-00X" row to the Master Issue List.

**Rule for main / merge:** No merge to `main` for an audit fix without: (a) the corresponding Master Issue List row marked `done`, (b) the prescribed (or area-default) test suite passing, and (c) **sponsor sign-off**. See [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3 for how to sign off. CI can enforce (b); (a) and (c) are process.

---

## 2. Test suite by area (defaults)

When "Test suite / verification" is empty for an issue, use this default for its **Area**:

| Area | Default test command / verification |
|------|-------------------------------------|
| execution, risk, trading_loop | `pytest tests/unit/execution/ tests/unit/risk/ tests/integration/ -v --tb=short` (exclude known flaky if needed) |
| signals | `pytest tests/unit/ -k "signal_engine or signal" -v --tb=short` |
| data, ingestion, factor-calculation | `pytest tests/unit/data/ tests/integration/test_data_ingestion.py -v` (or skip unit/data if too many failures; document) |
| logs, safety | `pytest tests/unit/ tests/integration/safety/ -v` |
| orchestration | `pytest tests/unit/ -k trading_loop -v` |
| migrations, DB | Manual: run migrations on a copy of DB or CI migration job |
| performance, cache | Manual / smoke: e.g. hit `/health/cache` and run one trading loop cycle |
| analytics | `pytest tests/unit/analytics/ -v --tb=short` |
| api | `pytest tests/unit/ tests/integration/ -v --tb=short` |

---

## 3. Known failing tests (do not block audit fixes)

These tests were already failing before audit fixes and should not block marking an issue `done` when the fix is correct. Prefer adding a Master Issue List row to fix or defer them.

| Test / suite | Failure | Reference |
|--------------|---------|-----------|
| `tests/unit/execution/test_reconciliation_service.py::test_data_client_initialization_failure_handled` | `BrokerReconciliationService` has no attribute `data_client` | [VALIDATION_SUMMARY.md](VALIDATION_SUMMARY.md) — M-032 |
| `tests/unit/data/` (e.g. `test_data_quality_fixes.py`) | Resolution monitor / invalid id | [VALIDATION_SUMMARY.md](VALIDATION_SUMMARY.md) — M-033 |
| `tests/integration/risk/test_kelly_edge_cases.py` | Missing `polytrader.risk.polymarket.kelly.types` | [AUDIT_FOLLOWUP_FIXES.md](AUDIT_FOLLOWUP_FIXES.md) §4.2 |

When running area-default tests, you may exclude the above (e.g. `--ignore=tests/integration/risk/test_kelly_edge_cases.py`) and still consider the fix validated; add or update the corresponding Master Issue List row so the flaky test is tracked.

---

## 4. Overlap avoidance and implementation order

- **Visibility:** The Master Issue List is the only place that shows "who is working on what." Before claiming, implementers (and agents) must read the list and avoid claiming an issue that’s already `claimed` or `in_progress` for the same file/component unless it’s an explicit handoff.

- **Cross-cutting issues:** For issues that span two areas (e.g. low_factor_coverage = data-collection + factor-calculation + signal_engine), assign **one owner** and put the other area in "Notes" (e.g. "Blocked by: factor-calculation service health"). One person or agent drives the fix so the other doesn’t implement a conflicting change.

- **Optional implementation phases:** To reduce concurrent edits to the same codebase:
  - **Phase A:** Only execution, risk, trading_loop (Kelly, smart_router, risk_enforcer, risk_manager).
  - **Phase B:** Signals and factor/signal_engine.
  - **Phase C:** Data pipeline, migrations, logs.
  Implementers in Phase A don’t touch signal_engine; once Phase A is done, move to Phase B. This is optional and can be relaxed if the team is small and communication is good.

---

## 5. Consolidation (after new agent reports)

After one or more agents produce a report:

1. Extract every finding/recommendation that implies an actionable issue (with file/path or log event if available).
2. For each, check the [Master Issue List](MASTER_ISSUE_LIST.md) for an existing row (same area + same title/symptom). If found, add the new source to that row; if not, append a new row with status `open`, owner TBD.
3. Add a line to the Master Issue List **Consolidation log**: "Report X merged on &lt;date&gt;; N new issues, M deduplicated."

Output: Master Issue List updated; no duplicate rows for the same fix.

---

## 6. Sponsor sign-off

Before merging an audit fix to `main`, the sponsor must sign off. **How:** Add a line to the Master Issue List **Changelog** (e.g. "M-00X signed off by &lt;name&gt; on &lt;date&gt;") or approve the PR, per your chosen process. Full options: [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3.
