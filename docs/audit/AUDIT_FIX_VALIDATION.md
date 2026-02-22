# Validating audit fixes: root cause and tests

**Purpose:** Before sponsor sign-off (Step C), validate that each fix addresses the **root cause** (not just the symptom) and that **tests** (unit and, where relevant, end-to-end) have been run. A second agent can do this review and produce a short validation report.

---

## 1. Root cause vs symptom

| Check | Root cause fix | Symptom-only (revisit or document) |
|-------|----------------|-------------------------------------|
| **Does the fix remove or correct the underlying failure?** | Yes — e.g. wrong type fixed, missing null check added, session used in correct scope. | No — e.g. exception swallowed, retry without fixing why it failed, log level changed so we stop seeing the error. |
| **Would the same failure recur in a slightly different form?** | No — the bug is fixed. | Yes — e.g. same pattern elsewhere, or only one code path fixed. |
| **Is the change in the right layer?** | Fix is in the component that caused the issue (e.g. signal_engine, factor_calculation_service, api route). | Fix is in a different layer (e.g. only in tests or only in logging). |

**Use:** For each fix in the sign-off queue, ask: "Does this fix the underlying reason the issue happened, or only hide/skip the symptom?" If symptom-only, either improve the fix or document the limitation and add a follow-up issue.

---

## 2. Tests: unit and end-to-end

| Level | What counts | For the 5 awaiting sign-off |
|-------|-------------|------------------------------|
| **Unit** | Prescribed test suite for the area (see [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md) §2) has been run and passed. | M-016: `pytest tests/unit/ -k "signal_engine or signal" -v`; M-035: `pytest tests/unit/ -k "api or intelligence"`; M-049: orderbook routes if any. M-019, M-025: manual/smoke. |
| **E2E / integration** | A path that exercises the fix in a realistic flow (e.g. one trading loop cycle, one discovery run, one API call through the app). | M-016: run paper trading for one cycle and confirm no `high_latency_detected` (or lower latency). M-019: run market_discovery and confirm it completes within timeout. M-025: run paper loop and check DB logs for no "Connection reset by peer" (or fewer). M-035: call intelligence API and confirm no blocking. M-049: call orderbook API and confirm response shape. |

**Use:** For each fix, confirm (a) unit (or prescribed) tests were run and passed, and (b) at least one E2E/smoke check was done (or document why not and any risk).

---

## 3. Optional: validation review by another agent

Before the sponsor signs off, you can run a **validation reviewer agent** to produce a short report per fix.

**Inputs for the reviewer:**
- [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — Done section (rows for M-016, M-019, M-025, M-035, M-049).
- [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md) — list of fixes awaiting sign-off.
- The actual code/branch/PR for each fix (or the repo state on the branch).

**Reviewer prompt** (paste into a new agent session):

---

**You are the audit fix validation reviewer.** Your job is to review the fixes in the sign-off queue and report for each: (1) Root cause or symptom? (2) Unit tests run? (3) E2E/smoke done or gap?

**Do this:**
1. Read [docs/audit/AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md) and [docs/audit/AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md). Use the criteria in AUDIT_FIX_VALIDATION (root cause vs symptom, unit vs E2E).
2. For each of **M-016, M-019, M-025, M-035, M-049**: locate the fix in the codebase (file and change). Assess:
   - **Root cause?** Does the change fix the underlying reason (not just hide the symptom)? One line: Yes / No / Partial, and why.
   - **Unit tests?** Was the prescribed suite run and passed? If not, what’s missing?
   - **E2E/smoke?** Was an end-to-end or smoke check done (e.g. one trading loop, one discovery run, one API call)? If not, suggest a minimal check or note "E2E gap: …".
3. Write your output in **docs/audit/AUDIT_FIX_VALIDATION_REPORT.md** (create or append). Format: one short section per ID (M-016, M-019, M-025, M-035, M-049) with the three answers and a **Recommendation:** Sign off / Revisit fix / Add test or E2E.

**Do not** merge or sign off; only produce the validation report. The sponsor uses the report to decide.

---

**Output:** A validation report the sponsor can use to decide sign-off or revisit. After the report exists, the sponsor still does the final sign-off (Changelog line + merge).

---

## 4. Where this fits in Step C

1. **Optional:** Run the validation reviewer agent (prompt above) → get **AUDIT_FIX_VALIDATION_REPORT.md**.
2. **Sponsor:** For each fix, use the report (or your own check) to confirm root cause + tests + E2E (or documented gap).
3. **Sponsor:** Then sign off as in [AUDIT_SIGNOFF_QUEUE.md](AUDIT_SIGNOFF_QUEUE.md): Changelog line + merge.

If you skip the agent review, the sponsor still checks root cause and tests manually before signing off.
