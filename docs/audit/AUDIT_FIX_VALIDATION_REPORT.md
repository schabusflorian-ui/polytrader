# Audit fix validation report

**Purpose:** Reviewer assessment of each fix in the sign-off queue: root cause vs symptom, unit tests, E2E/smoke. The sponsor uses this to decide sign-off or revisit. Criteria: [AUDIT_FIX_VALIDATION.md](AUDIT_FIX_VALIDATION.md).

**Generated:** 2026-02-22 (validation reviewer pass over codebase).

---

## M-016 — high_latency_detected (bulk signal upsert, tail flush, factor DTO)

- **Fix location:** `src/polytrader/signals/polymarket/signal_engine.py` — bulk `bulk_create_or_update(signals_to_persist)` (single round-trip), `signals_to_persist` list; `_enrich_context` accepts `factor_override` (MarketFactors DTO) so caller can pre-load factors and skip per-market DB queries.
- **Root cause?** **Yes.** The change removes N+1 signal writes (one bulk upsert) and avoids per-market factor DB queries in the hot path by passing pre-loaded factor DTOs.
- **Unit tests?** Prescribed: `pytest tests/unit/ -k "signal_engine or signal" -v`. Not run by this reviewer; sponsor to confirm.
- **E2E/smoke?** Suggested: run one paper trading cycle and confirm no `high_latency_detected` (or lower latency). E2E gap if not done: document or run once.
- **Recommendation:** **Sign off** once prescribed unit tests are run and passed; run one paper cycle (or document E2E gap).

---

## M-019 — market_discovery 300s timeout (max_markets_per_run, batch_size)

- **Fix location:** `src/polytrader/orchestration/scheduled_tasks/market_tasks.py` — `discover_markets()` uses `market_discovery_max_markets_per_run` (default 400) and `market_discovery_batch_size` (default 50); `config.py` defines both. Comment: "cap per run and smaller batch (root cause fix for timeout + connection resets)".
- **Root cause?** **Yes.** Limits work per run and shortens DB session hold, reducing timeout and connection resets.
- **Unit tests?** Prescribed: manual — run discovery; check scheduler logs. No unit suite for this task; manual is appropriate.
- **E2E/smoke?** Suggested: run market_discovery once and confirm it completes within timeout (e.g. &lt;250s or configured limit). E2E gap: run once and log result.
- **Recommendation:** **Sign off** after one discovery run completes successfully and logs look healthy.

---

## M-025 — Postgres connection reset (session acquisition retry on OperationalError)

- **Fix location:** Not found in current codebase. Master list and queue describe "session acquisition retry once on OperationalError" (Agent 6 root cause fixes, commit TBD). No `session()` implementation or wrapper with OperationalError retry was found in `src/` (database_circuit_breaker handles OperationalError for health checks, not session acquisition).
- **Root cause?** **Unknown.** If the fix is "retry session acquisition once on OperationalError", that would be a root-cause-level mitigation (transient connection resets). Cannot confirm without locating the fix.
- **Unit tests?** Prescribed: manual — run paper loop; check DB logs. Cannot confirm without fix in tree.
- **E2E/smoke?** Manual paper loop and DB logs. Cannot confirm without fix.
- **Recommendation:** **Revisit fix.** Confirm the fix is in a branch/PR and merged into the codebase; then re-run this validation. If the fix is not yet implemented, implement (e.g. session context manager that retries once on OperationalError) and then sign off.

---

## M-035 — Intelligence API: asyncio.to_thread in 3 routes

- **Fix location:** `src/polytrader/api/routes/intelligence.py` — `get_market_intelligence` (and callers) use `await asyncio.to_thread(intel_api.get_market_intelligence, market_id)` in three places (lines ~260, ~391, ~427). Sync API is no longer awaited directly, so the event loop is not blocked.
- **Root cause?** **Yes.** The blocking call is moved off the event loop; the underlying sync API is unchanged but no longer blocks async handlers.
- **Unit tests?** Prescribed: `pytest tests/unit/ -k "api or intelligence"` — 52 passed (per list). Sponsor to re-run if desired.
- **E2E/smoke?** Suggested: one GET to an intelligence endpoint; confirm no blocking/timeout. E2E gap: one manual API call suffices.
- **Recommendation:** **Sign off** once unit run is confirmed; optional one API call for smoke.

---

## M-049 — Orderbook API: use timestamp in /orderbook/markets/active

- **Fix location:** `src/polytrader/api/routes/orderbook.py` — `get_markets_with_orderbook_data` (GET `/markets/active`) filters by `OrderbookSnapshotModel.timestamp >= cutoff_time` (cutoff = now - 1 hour). Only markets with recent snapshots are returned.
- **Root cause?** **Yes.** The endpoint now uses snapshot timestamp so "active" is time-based (recent data), not just any snapshot.
- **Unit tests?** Prescribed: manual / pytest orderbook routes. Not run by this reviewer; sponsor to confirm.
- **E2E/smoke?** Suggested: GET /orderbook/markets/active and confirm response shape and that only recent markets appear. E2E gap: one manual call.
- **Recommendation:** **Sign off** after prescribed tests or one manual route check.

---

## Summary for sponsor

| ID    | Root cause | Unit / manual | E2E/smoke | Recommendation   |
|-------|------------|---------------|-----------|------------------|
| M-016 | Yes        | Confirm run   | Optional  | Sign off         |
| M-019 | Yes        | Manual run    | Optional  | Sign off         |
| M-025 | Unknown    | Fix not found | —         | Revisit fix      |
| M-035 | Yes        | 52 passed     | Optional  | Sign off         |
| M-049 | Yes        | Confirm       | Optional  | Sign off         |

**Next step:** For M-016, M-019, M-035, M-049: confirm test run (and optionally one E2E/smoke each), then add Changelog line and merge. For M-025: locate or implement the session-acquisition retry, then re-validate and add to sign-off.
