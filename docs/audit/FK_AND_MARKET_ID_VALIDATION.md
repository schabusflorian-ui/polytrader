# FK and market-id fix: testing and validation

**Purpose:** What is covered by tests, what remains for validation, and how to confirm the fix in production.

---

## 1. Does the fix solve the issues?

**Yes, in code:**

| Original issue | Fix | How it’s solved |
|----------------|-----|------------------|
| `outcomes_market_id_fkey` when updating `markets.id` | Canonicalize rewritten to INSERT new row → UPDATE all child tables → DELETE old row | No moment where a child row points at a missing parent; FKs are never violated. |
| `orderbook_snapshots_market_id_fkey` (insert with `0x...`) | All writers use `resolve_to_db_market_id`; repo rejects/skips `0x` | Only numeric DB ids are written; condition_id is never persisted as `market_id`. |
| `orderbook_skip_list` does not exist | Migration 075 + hardening in start_orderbook_collection | Migration creates table; script logs clearly when table is missing instead of failing silently. |

---

## 2. What is tested today

**Unit tests (all in repo):**

- **Resolver:** `TestResolveToDbMarketId` in `tests/unit/test_market_repository.py` — empty, condition_id not found, condition_id found but row still hex → None, condition_id → numeric, numeric found, numeric not found.
- **Canonicalize call path:** `TestGetOrCreateCanonicalize` / `TestUpsertCanonicalize` — get_or_create/upsert call `_canonicalize_market_id_to_numeric` when existing id is hex and new is numeric; canonicalize is **mocked**, so the real INSERT/UPDATE/DELETE is not run in unit tests.
- **Ingest when resolver returns None:** `tests/unit/test_orderbook_ingestion_resolver.py` — `ingest_snapshot("0x...", token)` with mocked resolver returning None → result `"error"`.
- **OrderbookSnapshotRepository:** Existing tests (e.g. create rejects 0x, accepts DB id) in `tests/unit/data/storage/test_orderbook_snapshot_repository.py`.

**Integration tests:**

- **Orderbook ingestion workflow:** `test_orderbook_ingestion_workflow` uses a **numeric** market id (`test_market_1`). It does **not** drive the condition_id → resolve path or the “resolver returns None” path against a real DB.
- **Canonicalize with real DB:** `tests/integration/test_market_canonicalize_integration.py::test_canonicalize_with_child_outcome_no_fk_violation` runs the real canonicalize (INSERT → UPDATE children → DELETE) against PostgreSQL: creates a market with hex id and an outcome row, then calls `upsert` with same slug and numeric id, and asserts no FK error and outcome points to the new id. It **skips** if the DB does not have the `market_aliases` table (migration 076). Run with a DB that has migrations applied to execute this test.

**Not covered end-to-end:**

- Orderbook **streaming** path: WebSocket message with `0x` → _store_snapshot → resolve → skip or create. (Logic is unit-level; no E2E test with real or test DB.)
- **Position sync** path: broker returns 0x → resolve → create_or_update. (Same.)
- **Production:** No automated E2E against live CLOB/WebSocket; confirmation is via deployment and log/DB checks.

---

## 3. What to run before/after deploy

**Before deploy:**

1. Run unit tests:  
   `pytest tests/unit/test_market_repository.py tests/unit/test_orderbook_ingestion_resolver.py tests/unit/data/storage/test_orderbook_snapshot_repository.py -v`
2. Run the new integration test (requires DB with `markets` and `outcomes`):  
   `pytest tests/integration/test_market_canonicalize_integration.py -v`
3. Run broader integration suite if you use it:  
   `pytest tests/integration/test_data_ingestion.py -v`

**After deploy:**

1. **Migration 075:** Ensure it has run where start_orderbook_collection (and any script using `orderbook_skip_list`) runs. If not, run:  
   `python deployment/railway/run-migrations.py` (or your migration command).
2. **Logs:** Confirm:
   - No `orderbook_snapshots_market_id_fkey` or `outcomes_market_id_fkey` violations.
   - When applicable: `orderbook_stream_skip_market_not_canonicalized`, `orderbook_market_not_canonicalized` (indicates resolver is used and non-canonical/unknown markets are skipped instead of causing FK errors).
3. **Optional:** If you have a way to trigger canonicalize (e.g. discovery upsert with slug match and hex → numeric), run it once and check logs for `market_id_canonicalized_to_numeric` and no FK errors.

---

## 4. Summary

- The **design** of the fix addresses both FK issues and the skip-list problem; behavior is **unit-tested** (resolver, ingest when resolver returns None, canonicalize call path with mock, repo guards).
- **Integration:** An integration test now runs the real canonicalize (INSERT/UPDATE children/DELETE) with a market that has an outcome row, to ensure no FK violation.
- **End-to-end:** There is no automated E2E test against live CLOB/WebSocket or live broker; **production validation** (migration 075, logs, absence of FK errors) is the final confirmation that the fix is active and the issues are resolved.
