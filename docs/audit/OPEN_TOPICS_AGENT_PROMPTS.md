# Open topics — agent prompts

**Purpose:** Self-contained prompts for agents to implement the **remaining open** audit items. Source: [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) P1/P2 Open. **Updated 2026-02-22.**

**Common context (paste for every agent):**

- Read **CLAUDE.md** (project rules). Read **ARCHITECTURE.md** (design).
- Before starting: **claim** the issue in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (set `status = in_progress`, `owner = <your agent>`).
- After implementing: run the **test suite** from the issue row (or [AUDIT_FIX_WORKFLOW.md](AUDIT_FIX_WORKFLOW.md)); set `status = done`, fill **Fix PR/commit**, add one line to **Changelog** in MASTER_ISSUE_LIST.
- Do not merge to `main` without sponsor sign-off. See [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3.

---

## M-028 — Execution paper fallback explicit/configurable (P1)

**Role:** Implement explicit/configurable paper fallback so production can disallow it.

**Prompt:**

You are implementing **M-028**: make execution service paper fallback **explicit and configurable** so production can disallow falling back to paper when the CLOB API fails.

**Context:**  
- `fallback_to_paper_on_error` already exists in `core/config.py` (default `False`) and is used in `execution/polymarket/execution_service.py` (sync and async paths). When CLOB fails, the service either falls back to paper (if True) or raises.  
- **Gap:** There is no **environment variable** or **deployment-level** way to enforce "no paper fallback" in production (e.g. Railway). If someone sets the config to True in code or via a different config source, live could still fall back to paper.

**Do this:**

1. **Claim M-028** in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md): set status `in_progress`, owner to your agent.
2. Add an **environment variable** (e.g. `POLYTRADER_ALLOW_PAPER_FALLBACK` or `ALLOW_PAPER_FALLBACK`) that is read in `core/config.py` and overrides or feeds `fallback_to_paper_on_error`. Prefer: production defaults to disallow (False); explicit env required to allow paper fallback.
3. Document the env in **docs/ENVIRONMENT_VARIABLES.md** and in **ARCHITECTURE.md** or runbooks if relevant (e.g. "In production, set ALLOW_PAPER_FALLBACK=false or leave unset").
4. Add or extend **unit tests** in `tests/unit/execution/` so that: (a) when the env is False or unset, CLOB failure raises (no paper fallback); (b) when the env is True, CLOB failure triggers paper fallback. Mock CLOB failure and assert no call to paper_service when fallback is disallowed.
5. Run: `pytest tests/unit/execution/ tests/integration/ -v` (or the suite from MASTER_ISSUE_LIST). Fix any regressions.
6. In MASTER_ISSUE_LIST: set M-028 `status = done`, fill **Fix PR/commit**, add Changelog line: "M-028 done — env ALLOW_PAPER_FALLBACK, docs, unit tests."

**Deliverables:**  
- Code: `core/config.py` (env wiring), `execution/polymarket/execution_service.py` (if any logic change beyond config).  
- Docs: ENVIRONMENT_VARIABLES.md (and optionally runbook).  
- Tests: unit tests for disallow/allow paper fallback.  
- MASTER_ISSUE_LIST: claimed → done, Changelog line.

**Links:**  
- [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (M-028 row).  
- [FULL_TRADING_CAPABILITY_AND_FOLLOWUP.md](FULL_TRADING_CAPABILITY_AND_FOLLOWUP.md) §2.1 (execution paper fallback).  
- Repo: `src/polytrader/core/config.py`, `src/polytrader/execution/polymarket/execution_service.py`, `docs/ENVIRONMENT_VARIABLES.md`.

---

## M-033 — Pre-existing: test_data_quality_fixes resolution monitor invalid id (P2)

**Role:** Fix or quarantine the failing test so the audit is not blocked.

**Prompt:**

You are implementing **M-033**: fix or resolve the **pre-existing** test failure related to **resolution monitor** and **invalid id** (e.g. in a test_data_quality_fixes or resolution_monitor test under `tests/unit/data/` or similar).

**Context:**  
- This is a **pre-existing** test issue; it does not block other audit fixes.  
- Goal: either fix the test (correct assertion or fixture) or quarantine/skip it with a clear reason so `pytest tests/unit/data/ -v` passes and the suite is stable.

**Do this:**

1. **Claim M-033** in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md): set status `in_progress`, owner to your agent.
2. **Locate** the failing test: run `pytest tests/unit/data/ -v` and note the failing test name and error (e.g. "invalid id", "resolution monitor", "data_quality"). Search the repo for `resolution_monitor`, `data_quality`, or `invalid` under `tests/`.
3. **Decide:** (a) **Fix** — correct the test (valid id, proper mock, or fixture) so it passes; or (b) **Quarantine** — skip the test with `@pytest.mark.skip(reason="...")` or move to a separate file with a clear comment that it is pre-existing and deferred. Prefer fix if low effort.
4. Run: `pytest tests/unit/data/ -v`. Ensure no regressions.
5. In MASTER_ISSUE_LIST: set M-033 `status = done`, fill **Fix PR/commit**, add Changelog line: "M-033 done — test_data_quality_fixes / resolution monitor test fixed or quarantined."

**Deliverables:**  
- Code: test file(s) under `tests/unit/data/` (or wherever the failure lives).  
- MASTER_ISSUE_LIST: claimed → done, Changelog line.

**Links:**  
- [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (M-033 row).  
- Repo: `tests/unit/data/`, `src/polytrader/execution/polymarket/resolution_monitor.py`.

---

## M-051 — Log retention/export for compliance (optional) (P2)

**Role:** Design and document whether compliance requires long-term log retention or export; recommend approach.

**Prompt:**

You are addressing **M-051**: **log retention/export for compliance** — decide and document whether compliance (e.g. audit trail, regulatory) requires long-term retention or export of logs, and recommend an approach.

**Context:**  
- Today logs are typically ephemeral (e.g. Railway, stdout). There is no documented policy for retention or export.  
- This is **optional** and **design/ops**; no code change is required unless we decide to implement persistence or forwarding.

**Do this:**

1. **Claim M-051** in [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md): set status `in_progress`, owner to your agent.
2. **Research:** Review existing logging (structlog, audit logger in trade path, Railway log limits). See [RAILWAY_AUDIT_AGENT4_LOGS_REPORT.md](RAILWAY_AUDIT_AGENT4_LOGS_REPORT.md) and any compliance or runbook docs.
3. **Decide and document:**  
   - If compliance **does not** require long-term retention: add a short section to a doc (e.g. `docs/audit/M051_LOG_RETENTION_DECISION.md` or a runbook) stating "No long-term log retention required; current ephemeral logging is sufficient." and why.  
   - If compliance **does** require it: document the requirement and recommend an approach (e.g. log forwarding to S3/GCS, DB table for audit events, external log aggregator). Optionally add a follow-up issue for implementation.
4. In MASTER_ISSUE_LIST: set M-051 `status = done`, fill **Fix PR/commit** with the doc path, add Changelog line: "M-051 done — log retention/export decision documented."

**Deliverables:**  
- Doc: decision and rationale (and optional implementation plan).  
- MASTER_ISSUE_LIST: claimed → done, Changelog line.

**Links:**  
- [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (M-051 row).  
- [RAILWAY_AUDIT_AGENT4_LOGS_REPORT.md](RAILWAY_AUDIT_AGENT4_LOGS_REPORT.md).  
- Repo: `docs/`, logging in `src/polytrader/` (e.g. trade_planner audit logger).
