# Prioritized fix backlog (Step D)

**Owner:** Audit backlog owner. Keep in sync with [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

**Agent prompts:** Self-contained prompts for other agents to implement open items: [OPEN_TOPICS_AGENT_PROMPTS.md](OPEN_TOPICS_AGENT_PROMPTS.md) (M-028, M-033, M-051).

**Purpose:** Clear order of work so the most important issues get fixed first. Use with [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md): claim → implement → test → done → sign-off → merge. Source: [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

---

## Before starting new work: complete Step C

Finish the [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md): sign off and merge the **8 items** (M-016, M-019, M-025, M-035, M-049, M-021, M-009, M-010). Then use this backlog for **open** issues only.

---

## Order of work

### 1. P0 — All done

All P0 items (M-005, M-006, M-007, M-008, M-021) are **done**. Await sponsor sign-off for those in the queue. No P0 open.

---

### 2. P1 — Open (one item)

| Order | ID    | Title | Area | Test suite |
|-------|-------|-------|------|------------|
| 1     | M-028 | Execution paper fallback explicit/configurable | execution | pytest tests/unit/execution/ tests/integration/ -v |

**Done and in sign-off queue (not open):** M-009, M-010, M-011, M-012, M-013, M-014, M-017, M-034, M-044 — see Done in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

Claim M-028 in the Master Issue List (set Owner, status in_progress), then implement, run the test suite, then set done + Fix PR/commit, then sponsor sign-off + merge.

---

### 3. P2 — Open (optional / defer)

| ID    | Title | Notes |
|-------|-------|-------|
| M-033 | Pre-existing: test_data_quality_fixes resolution monitor invalid id | Do not block audit. |
| M-051 | Log retention/export for compliance (optional) | Design/ops decision. |

**Done (removed from open):** M-030, M-031, M-032, M-036, M-037, M-038, M-040, M-041, M-042, M-043 — see Done in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).

Defer or close as wont_fix any you decide not to do; set status to `deferred` and note why in the Master Issue List.

---

## Where to update status

- **Master Issue List:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — claim (Owner, status), Fix PR/commit, Changelog on sign-off.
- **Fix workflow:** [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) — claim → implement → test → close; test-by-area mapping.
