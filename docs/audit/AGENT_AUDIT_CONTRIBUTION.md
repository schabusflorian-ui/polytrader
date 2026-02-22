# Where agents add their info — and how you sign off

**Quick reference** for audit agents (and implementers) on where to write findings, and for the sponsor on how to sign off changes.

---

## 1. Where do agents add their info?

| What | Where |
|------|--------|
| **Audit report** (findings, diagrams, recommendations) | **Your own report file** in `docs/audit/`, e.g. `RAILWAY_AGENT_2_SIGNAL_REPORT.md`, `AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md`, or a new file named by agent/scope (e.g. `F2_FACTORS_REPORT.md`). Do not overwrite another agent’s report. |
| **New issues** (actionable findings from your report) | After you publish your report, a **consolidation** step adds them to **[MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)** (deduplicated). You can propose rows: "Add to Master Issue List: title, area, priority, test suite." |
| **Issue status when you fix something** | **MASTER_ISSUE_LIST.md** only. When you claim: set `status = claimed`, `owner = <you/your agent>`. When you finish: set `status = done`, fill **Fix PR/commit**, add one line to **Changelog** (e.g. "M-00X done — &lt;short description&gt;"). |
| **Consolidation log** (when merging a report into the list) | In **MASTER_ISSUE_LIST.md**, **Consolidation log** table: add a row "Report X merged on &lt;date&gt;; N new issues, M deduplicated." |

**Summary:** Reports live in their own files under `docs/audit/`. The single place for issue status, ownership, and fix links is **MASTER_ISSUE_LIST.md**. Always update the list when you claim or complete a fix; add a Changelog line when you close an issue.

---

## 2. Short prompt to give agents

Paste this (plus the agent’s specific scope from [RAILWAY_AUDIT_AGENT_PROMPTS.md](RAILWAY_AUDIT_AGENT_PROMPTS.md) or [RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md](RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md)):

---

**Audit contribution rules:**

1. **Report:** Write your audit report in `docs/audit/` under a clear filename (e.g. by agent number or focus). Do not edit another agent’s report.
2. **Issues:** Propose new issues for the Master Issue List (title, area, priority, suggested test suite). A human or consolidator will merge them into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) and update the Consolidation log.
3. **Fixes:** Before implementing a fix, **claim** the issue in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (set status `claimed` or `in_progress`, owner). After implementing, run the test suite from [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) (or the issue row), then in the list set `status = done`, fill **Fix PR/commit**, and add one line to **Changelog**.
4. **Sign-off:** Do not merge to `main` until the sponsor has signed off (see below). You can open a PR and leave it for sponsor review.

---

---

## 3. How do I sign off changes?

As **sponsor**, you sign off so that no audit fix reaches `main` without your approval.

**Option A — Changelog sign-off (recommended)**  
- When you’re happy with a fix (you’ve reviewed the PR and the Master Issue List row):
- In **[MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)**, add a line to the **Changelog** table, e.g.:  
  `| 2026-02-22 | M-005 signed off by Your Name | Kelly fix merged. |`
- Then merge the PR to `main`.

**Option B — PR approval only**  
- You approve the PR in GitHub (or your workflow). No separate Changelog line. The rule is: "No merge to main without sponsor approval of the PR."

**Option C — Explicit sign-off column**  
- Add an optional **Sign-off** column to the Master Issue List for `done` rows (e.g. "Signed off by X on YYYY-MM-DD"). When you sign off, fill that cell for the issue; then merge the PR.

**Recommendation:** Use **Option A**: one Changelog line per signed-off fix (e.g. "M-00X signed off by &lt;name&gt; on &lt;date&gt;"). That keeps a clear audit trail in one place and doesn’t require changing the table layout.

**Rule:** No merge to `main` for an audit fix until: (1) Master Issue List row is `done` and Fix PR/commit is set, (2) the prescribed test suite has passed, and (3) you have signed off (Changelog line or PR approval, per your choice above).
