# Prioritized fix backlog (Step D)

**Purpose:** Clear order of work so the most important issues get fixed first. Use with [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md): claim → implement → test → done → sign-off → merge. Source: [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

---

## Before starting new work: complete Step C

Finish the [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md): sign off and merge M-016, M-019, M-025 (once fix is located/implemented), M-035, M-049. Then use this backlog for **open** issues.

---

## Order of work

### 1. P0 — Do first (one at a time)

| Order | ID    | Title | Area | Test suite |
|-------|-------|-------|------|------------|
| 1     | M-005 | Kelly Engine undefined variables | risk | pytest tests/unit/risk/ tests/integration/ -v --tb=short |
| 2     | M-006 | Smart Router market.midpoint AttributeError | execution | pytest tests/unit/execution/ -v --tb=short |
| 3     | M-007 | Risk Manager undefined adjusted_risk | risk | pytest tests/unit/risk/ -v --tb=short |
| 4     | M-008 | Risk Manager time_to_close / 3600 TypeError | risk | pytest tests/unit/risk/ -v --tb=short |
| 5     | M-021 | Async/sync mixing (17+ P0) | execution, api | pytest tests/unit/ tests/integration/ -v |

Claim in the Master Issue List (set Owner, status in_progress), then implement, run the test suite, then set done + Fix PR/commit, then sponsor sign-off + merge.

---

### 2. P1 — After P0 (by priority)

| Order | ID    | Title | Area |
|-------|-------|-------|------|
| 6     | M-009 | Risk Enforcer position calculation ignores order side | risk |
| 7     | M-010 | Risk Enforcer drawdown check failures silently ignored | risk |
| 8     | M-012 | Edge Calculator missing instance variables | risk |
| 9     | M-013 | Risk Manager position calculation ignores order side | risk |
| 10    | M-014 | Risk Manager order mutation in validate_order | risk |
| 11    | M-028 | Execution paper fallback explicit/configurable | execution |
| 12    | M-017 | Stale subscriptions (subscription_health_check 96%+) | data |
| 13    | M-034 | low_factor_coverage (fresh_pct=0.0) | data, signals |
| 14    | M-044 | ML OrderbookFeatures get_snapshot(outcome_id) | api, ml |
| 15    | M-011 | Trading Loop no tests for orchestrator | orchestration (optional/defer) |

Use **implementation phases** ([AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) §4) if multiple people work in parallel: Phase A = execution/risk; Phase B = signals; Phase C = data/logs — to avoid editing the same files.

---

### 3. P2 — Then (or defer)

| ID    | Title |
|-------|-------|
| M-030 | Signal Engine latency tracking scope |
| M-031 | Stale websocket_connection_closed — log code/reason |
| M-032 | test_reconciliation_service data_client (pre-existing) |
| M-033 | test_data_quality_fixes resolution monitor (pre-existing) |
| M-051 | Log retention/export for compliance (optional) |
| M-040 | Intelligence cache not shared |
| M-041 | Intelligence discovery has no timeout |
| M-042 | Intelligence enrichment failure only logged |
| M-043 | Intelligence analyzer/collector session scope (DetachedInstance) |

Defer or close as wont_fix any you decide not to do; set status to `deferred` and note why in the Master Issue List.

---

## Where to update status

- **Master Issue List:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — claim (Owner, status), Fix PR/commit, Changelog on sign-off.
- **Fix workflow:** [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) — claim → implement → test → close; test-by-area mapping.
