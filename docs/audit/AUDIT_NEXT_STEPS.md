# Audit next steps — after all agent contributions

**Owner:** Audit backlog owner (maintain this file and [AUDIT_PRIORITIZED_BACKLOG.md](AUDIT_PRIORITIZED_BACKLOG.md), [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md)).

**Context:** All agent reports are in. There is duplication (same issue in several reports, same ID used for different issues), and several fixes are marked "done" but "await sponsor sign-off." This doc suggests a clear sequence so you solve real issues without a mess.

---

## 0. Current state (as of 2026-02-22)

| Step | Status | Notes |
|------|--------|-------|
| **A — Consolidation** | Done | M-035 collision resolved; IDs unique. P1/P2 Open cleaned: done items removed from Open tables. |
| **B — Executive summary** | Done | [AUDIT_EXECUTIVE_SUMMARY.md](AUDIT_EXECUTIVE_SUMMARY.md). |
| **C — Sign-off queue** | In progress | 8 items awaiting sponsor sign-off (M-016, M-019, M-025, M-035, M-049, M-021, M-009, M-010). See [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md). |
| **D — Prioritized backlog** | Updated | P0: all done. P1 open: **M-028** only. P2 open: **M-033**, **M-051**. See [AUDIT_PRIORITIZED_BACKLOG.md](AUDIT_PRIORITIZED_BACKLOG.md). |

**Open work:** Sign off and merge the queue items; then fix **M-028** (execution paper fallback). P2 (M-033, M-051) optional/defer.

**Prompts for other agents:** [OPEN_TOPICS_AGENT_PROMPTS.md](OPEN_TOPICS_AGENT_PROMPTS.md) — copy-paste prompts for M-028, M-033, M-051.

---

## 1. What you have

- **Reports (14+):** Agent 1–6, F1–F6, LOG_DERIVED_FIXES_PROPOSAL, AGENT_6_ROOT_CAUSE_FIXES_CONTRIBUTION, WHATS_NEXT_HOW_TO_FIX, RAILWAY_AUDIT_FOLLOWUP_FIXES, etc.
- **Single issue list:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — but **M-035 was reused for 5 different issues** (orderbook API, signal engine hardening, factor_calculation datetime, audit logger, intelligence API). Other overlap exists between reports and the list.
- **Done but not signed off:** Changelog shows multiple fixes "Await sponsor sign-off before merge to main" (e.g. M-019, M-016, M-025, F3/F4 fixes).

---

## 2. Recommended order of operations

### Step A — Consolidation and ID cleanup (one pass)

**Goal:** One issue = one ID; no duplicate rows; new findings from reports are in the list, duplicates merged.

1. **Fix M-035 collision:** In [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md), keep **M-035 for exactly one issue** (e.g. Intelligence API async fix — it’s the one in the P1 table). For the others that were logged as "M-035 done", assign **new IDs** (e.g. M-047 … M-051) and give each a single row in the Done section with the correct title and fix reference. Remove duplicate "M-035" rows from Done so only one M-035 remains.
2. **Deduplicate by symptom:** Scan all report files; for each actionable finding, check if the list already has that issue (same area + same root cause). If yes, add the report name to the **Source** cell and do not add a new row. If no, add one row with a new ID (open or done as appropriate).
3. **Consolidation log:** Add one line: "2026-02-22 (or today): Full consolidation pass; M-035 collision resolved (M-035 = Intelligence API; N other issues re-ID’d); M new issues added, L deduplicated."
4. **Optional:** Merge or archive duplicate process docs so there’s one place to look:
   - Keep [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) and [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md); keep [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md).
   - Consider archiving or folding [RAILWAY_AUDIT_FOLLOWUP_FIXES.md](RAILWAY_AUDIT_FOLLOWUP_FIXES.md) into [AUDIT_FOLLOWUP_FIXES.md](AUDIT_FOLLOWUP_FIXES.md) (or vice versa) and [WHATS_NEXT_HOW_TO_FIX.md](WHATS_NEXT_HOW_TO_FIX.md) into FOLLOW_UP_ITEMS / this doc, so "what to do next" lives in Master Issue List + this file.

**Output:** Master Issue List with unique IDs, no M-035 reuse, and a clean Consolidation log.

---

### Step B — Executive summary (from plan §5)

**Goal:** One-page view for stakeholders: top risks and top improvements.

1. From the **Master Issue List** (after Step A), list:
   - **Top 10 risks:** P0 open + highest-impact P1 open (e.g. Kelly, Smart Router, Risk Manager, Risk Enforcer, async/sync, low_factor_coverage, stale subscriptions).
   - **Top 5 improvements:** Either "fix X" for the above, or already-done items that need sign-off and merge (e.g. Agent 6 root cause fixes, F3 intelligence API, F4 orderbook).
2. Write a short **Executive summary** (e.g. in [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §5 or a new `AUDIT_EXECUTIVE_SUMMARY.md`) with:
   - 2–3 sentences on current state (e.g. "N P0 open, M done awaiting sign-off, L done and merged").
   - Bullet list: Top 10 risks.
   - Bullet list: Top 5 improvements (with owner or "sponsor sign-off" where relevant).

**Output:** One place (doc or plan section) that tells management  
→ **Done:** [AUDIT_EXECUTIVE_SUMMARY.md](AUDIT_EXECUTIVE_SUMMARY.md). "what’s wrong" and "what we’re doing next."

---

### Step C — Sign-off queue (don’t merge in a mess)

**Goal:** Sponsor reviews and signs off only the fixes that are correct and tested; then merge in a controlled way.

**Checklist:** **[AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md)** — lists M-016, M-019, M-025, M-035, M-049 (awaiting sign-off) with checkboxes and instructions.

1. **List "done, awaiting sign-off":** From the Changelog and the list, collect every issue that is **done** but not yet merged/signed off. Examples: M-019 (market_discovery), M-016 (high_latency), M-025 (Postgres retry), F3 intelligence API (M-035), F4 orderbook (M-049). After Step A, each has a unique ID. (Done: see AUDIT_SIGNOFF_QUEUE.md.)
2. **Per fix:** For each, confirm (a) the code change is in a branch/PR, (b) the prescribed test suite has been run and passed (or documented skip), (c) you’re happy to merge. Then add a **Changelog** line: "M-0XX signed off by &lt;your name&gt; on &lt;date&gt;." Then merge that PR.
3. **Batch or one-by-one:** Either sign off and merge one PR at a time, or batch-review and then merge in priority order (e.g. all P0/P1 fixes first).

**Output:** No "done" fix left in limbo; every signed-off fix is merged to main and the list’s Changelog shows it.

---

### Step D — Prioritized fix backlog (solve real issues next)

**Goal:** Order remaining work so the most important issues get fixed first without overlapping work.

1. **P0 first:** From the list (after Step A), all **P0 open** (Kelly M-005, Smart Router M-006, Risk Manager M-007/M-008, async/sync M-021) — fix and test one at a time; claim in the list, then implement, then run tests, then done + sign-off + merge.
2. **P1 next:** Then **P1 open** (Risk Enforcer M-009/M-010, Edge Calculator M-012, Risk Manager M-013/M-014, stale subscriptions M-017, low_factor_coverage M-034, execution paper fallback M-028, ML orderbook M-044, etc.). Optionally use **implementation phases** ([AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) §4): Phase A = execution/risk only; Phase B = signals; Phase C = data/logs, to avoid two people editing the same file.
3. **P2 and optional:** Then P2 open (M-030, M-031, M-032, M-033, M-036, M-040–M-043). Defer or close as "wont_fix" any that you decide not to do; set status to `deferred` and note why in the list.

**Output:** A clear "next issue to work on" at any time, and no duplicate ownership.  
→ **Done:** [AUDIT_PRIORITIZED_BACKLOG.md](AUDIT_PRIORITIZED_BACKLOG.md)

---

### Step E — Ongoing: one report = one consolidation update

**Goal:** After Step A, when a **new** agent report arrives, don’t re-create a mess.

1. Run **Consolidation** ([AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) §5): extract findings → match to existing rows (same area + symptom) or add new rows with **new IDs** (never reuse an ID).
2. Add one line to the **Consolidation log** in the list.
3. When implementing a fix, always **claim** the issue (owner, status), then **done** + Fix PR/commit, then **sponsor sign-off** + merge.

---

## 3. Summary table

| Step | What | Output |
|------|------|--------|
| A | Consolidation + ID cleanup (fix M-035, dedupe, new IDs where needed) | Single clean Master Issue List |
| B | Executive summary (top 10 risks, top 5 improvements) | One doc or plan section |
| C | Sign-off queue (review done-but-not-merged, sign off, merge) | All approved fixes merged |
| D | Prioritized backlog (P0 → P1 → P2, optional phases) | Clear "what to fix next" |
| E | Ongoing (one consolidation per new report, no ID reuse) | No new duplication |

---

## 4. Where to do it

- **Master Issue List:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — do Step A and E here; Changelog for sign-offs (Step C).
- **Executive summary:** [AUDIT_EXECUTIVE_SUMMARY.md](AUDIT_EXECUTIVE_SUMMARY.md) (Step B).
- **Process:** [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md), [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) — no structural change; use them for claim → implement → test → close and sign-off (Steps C, D).

Start with **Step A** so the list is the single source of truth with unique IDs; then **Step C** so nothing "done" is left unmerged; then **Step B** and **Step D** so you have a clear story and a clear backlog.
