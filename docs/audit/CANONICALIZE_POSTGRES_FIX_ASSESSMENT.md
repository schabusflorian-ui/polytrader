# Canonicalize Postgres Fixes — Are They Enough for Trading?

**Date:** 2026-02-23  
**Context:** Postgres logs showed `kelly_bet_sizing_history` does not exist, then "current transaction is aborted", then `cross_platform_prices.polymarket_market_id` column does not exist.

---

## 1. Do these fixes actually fix the issue?

**Yes, for the specific Postgres errors you saw.**

| Log error | Cause | Fix applied |
|-----------|--------|-------------|
| `relation "kelly_bet_sizing_history" does not exist` | Child-table list includes tables that don’t exist in every deployment. | Each child UPDATE runs in `session.begin_nested()` (savepoint). We catch `(ProgrammingError, StatementError)` and skip when the message contains `"does not exist"`, `"undefinedtable"`, `"relation"`, or `"column"`. So the failed UPDATE only rolls back the savepoint; the main transaction continues and later tables (e.g. `market_metrics`) run. |
| `current transaction is aborted, commands ignored until end of transaction block` | After the first failed UPDATE, the transaction was left aborted because the failure wasn’t isolated. | Savepoint isolation + catch and skip (no re-raise) means the next statement runs in a clean transaction. |
| `column "polymarket_market_id" does not exist` (on `cross_platform_prices`) | Canonicalize was updating the wrong table. `cross_platform_prices` has `cross_platform_market_id` (FK to `cross_platform_markets`), not `polymarket_market_id`. | Child-table list changed from `("cross_platform_prices", "polymarket_market_id")` to `("cross_platform_markets", "polymarket_market_id")`. The table that actually has the FK to `markets.id` is `cross_platform_markets`. |

**Code path:** Canonicalize runs when a market is created/updated and the existing DB row has a hex id (condition_id) while the incoming market has a numeric id (e.g. from Gamma). It’s used from `create_or_update` in `MarketRepository` (by market discovery / sync). The two loops (merge path and INSERT/UPDATE/DELETE path) both use `begin_nested()` and the same exception handling.

**Caveat:** If the DB driver or SQLAlchemy version leaves the connection in a bad state despite the savepoint rollback, you could still see "transaction is aborted" in rare cases. If that happens, we’d need to add an explicit rollback of the savepoint in the `except` block. **Verification:** Integration test `test_canonicalize_completes_when_child_table_missing` asserts that when a child table is missing, canonicalize still completes and the transaction commits (see `tests/integration/test_market_canonicalize_integration.py`).

---

## 2. Will trading run as expected?

**Market identity / canonicalize:** Yes. After these fixes:

- Canonicalize no longer fails on missing tables or wrong column; the transaction doesn’t abort, so market_metrics and other child tables get updated and the hex → numeric swap completes.
- Orderbook ingestion, streaming, position sync, and resolution monitor already use `resolve_to_db_market_id` and skip or reject when the market isn’t resolved (no FK violations from 0x in `orderbook_snapshots` or `positions`).

**Trading as a whole** depends on more than this. From the audit and backlog:

- **P0:** Backlog says “All P0 done” (sign-off queue). So execution service (imports, fail-open risk, paper fallback), trading loop session usage, Kelly, smart router, risk manager were addressed.
- **P1 open:** M-028 (execution paper fallback explicit/configurable) is listed as done in the Master Issue List changelog; confirm it’s merged and that `POLYTRADER_ALLOW_PAPER_FALLBACK` is set as intended in production.
- **Pre-existing test failures:** The test run you did still had 65 failed + 8 errors (position exits API, agent lifecycle, deployment gatekeeper, etc.). Those are separate from the canonicalize/Postgres fixes; they don’t block the *current* production Postgres path but indicate tech debt and possible regressions elsewhere.

So: **for the market-id and canonicalize path, trading should run as expected.** For full “trading as expected” you still need to confirm P0/P1 fixes are deployed and that you’re comfortable with the known test failures and any other open audit items.

---

## 3. What other issues should we resolve first?

**Before relying on live trading:**

1. **Confirm deployment state**
   - P0 execution/paper-trading fixes are in the build you deploy (see `.cursor/audit/000_AUDIT_INDEX.md` and `001_execution_service_findings.md`).
   - M-028 (paper fallback) is merged and env is set; avoid silent fallback to paper if you intend live.

2. **Optional but recommended**
   - Run the integration/E2E tests that pass (e.g. `test_market_id_resolution_e2e.py`) in a staging/CI environment with Postgres.
   - Fix or quarantine the failing tests (e.g. position exits, agent lifecycle, deployment gatekeeper) so the suite is green or clearly scoped.

3. **From the backlog**
   - **M-028** – Execution paper fallback: already marked done; ensure it’s merged and documented in runbooks.
   - **M-033** – Resolution monitor invalid id (test_data_quality_fixes): marked done; no blocking.
   - **M-051** – Log retention/export: optional/compliance; can be deferred.

4. **Operational**
   - After deploying the canonicalize fixes, watch Postgres logs for a few hours: you should see no more `relation "kelly_bet_sizing_history" does not exist` or `column "polymarket_market_id" does not exist` or “current transaction is aborted” caused by this path. If you do, we can add explicit savepoint rollback or narrow the child-table list further.

**Summary:** The canonicalize/Postgres changes fix the issues they target and are what you need for this part of trading to run. Broader “trading as expected” depends on having the critical execution and risk fixes deployed and on how much you want to clean up the remaining test failures and backlog items before going fully live.
