# Agent 6 — Root Cause Fixes Contribution

**Audit contribution rules:** This report follows [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2. Report is in `docs/audit/` under this filename; no other agent’s report was edited.

**Scope:** Implementation of root cause fixes from the Root Cause Analysis plan (market_discovery timeout, signal_generation_sync latency, Postgres connection reset). Builds on [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md).

---

## 1. What was implemented

| Fix | Location | Change |
|-----|----------|--------|
| **Discovery cap and batch** | config.py, market_tasks.py | `market_discovery_max_markets_per_run` (default 400), `market_discovery_batch_size` (default 50). `discover_markets(..., max_markets=..., limit=batch_size)` so each run is bounded and session hold shortened. |
| **Tail results flush** | signal_engine.py | After `_persist_results` and `_persist_signals` in `generate_signals_sync`, call `self.flush_results()` so the last chunk (&lt; 50) is always persisted. |
| **Bulk signal persist** | signal_repository.py, signal_engine.py | `SignalRepository.bulk_create_or_update(signals)`; `_persist_signals` uses it (one round-trip per batch) with fallback to per-signal loop on failure. |
| **Factor DTO/ORM** | signal_engine.py `_enrich_context` | Factor override handling uses `getattr` and supports both MarketFactors (DTO) and ORM attributes (`is_politics` / `category_politics`), avoiding factor_enrichment_failed and N+1 when planner passes DTOs. |
| **Discovery batch size** | config.py, market_tasks.py | `market_discovery_batch_size` (default 50) so each API/session batch is smaller (shorter connection hold). |
| **Session retry on reset** | database.py | In `session()`, `_create_session()` retries once on `OperationalError` when message contains "connection", "reset", or "peer". |

---

## 2. Report (where to add your info)

- **Report:** This file is the Agent 6 root-cause-fixes report. The main performance/cache report remains [AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md](AGENT_6_PERFORMANCE_CACHE_COST_REPORT.md); this one is additive and does not edit it.

---

## 3. Issues (proposed for Master Issue List)

Proposed for a consolidator to merge into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (deduplicate by area + title):

| Title | Area | Priority | Suggested test suite |
|-------|------|----------|----------------------|
| signal_engine _persist_results tail never flushed (&lt; 50 results) | signals | P2 | pytest tests/unit/ -k signal_engine -v |
| SignalRepository bulk upsert for _persist_signals (N round-trips) | signals, performance | P2 | pytest tests/unit/ -k signal_engine -v; integration signal persist |

Existing list issues that were addressed by this contribution:

- **M-019** (market_discovery 300s timeout): Addressed by max_markets per run, batch size, and existing timeout config. Set to **done** in Master Issue List; Fix PR/commit and Changelog updated.
- **M-016** (high_latency_detected signal_generation_sync): Addressed by bulk signal persist, tail flush, and factor DTO handling. Set to **done** in Master Issue List; Fix PR/commit and Changelog updated.
- **M-025** (Postgres "Connection reset by peer"): Addressed by session acquisition retry in database.py. Set to **done** in Master Issue List; Fix PR/commit and Changelog updated.

---

## 4. Fixes (claim → implement → test → done)

- **Claim:** The fixes above were implemented in response to the Root Cause Analysis plan; the corresponding open issues (M-019, M-016, M-025) are updated in the Master Issue List to **done** with Fix PR/commit placeholder and Changelog lines.
- **Implement:** Done (see §1).
- **Test:** Run: `pytest tests/unit/ -k "signal_engine or signal or market_tasks or config" -v --tb=short` (and relevant integration tests if available). Prescribed suites in the issue rows apply.
- **Done:** In [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md): M-019, M-016, M-025 set to `status = done`, **Fix PR/commit** set to placeholder until sponsor supplies commit/PR; one Changelog line per issue per contribution rules.

---

## 5. Sign-off

**Do not merge to `main` until the sponsor has signed off** per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §3 (Changelog sign-off or PR approval).

---

## 6. Consolidation log (for consolidator)

When merging this report’s proposed issues into the Master Issue List, add a row to the **Consolidation log** in MASTER_ISSUE_LIST.md:

`| 2026-02-22 | AGENT_6_ROOT_CAUSE_FIXES_CONTRIBUTION.md | M-019, M-016, M-025 done; 2 proposed (persist tail flush, bulk signal upsert) | — |`
