# Postgres: orderbook_snapshots FK Violations (Production Log Analysis)

**Date:** 2026-02-22  
**Source:** Production PostgreSQL logs  
**Severity:** Critical (P0) – repeated insert failures and client disconnects

---

## Summary

PostgreSQL logs show repeated:

- `ERROR: insert or update on table "orderbook_snapshots" violates foreign key constraint "orderbook_snapshots_market_id_fkey"`
- `DETAIL: Key (market_id)=(0x5346538cbfc880da50fe6b269a47e4f7cd8a38b2b120d85b1bc392d8cde6ced4) is not present in table "markets".`

Additional log lines (`Connection reset by peer`, `unexpected EOF on client connection with an open transaction`) are consistent with clients failing after the first error and not completing the transaction block.

---

## Root Cause

**Two different code paths write to `orderbook_snapshots`:**

1. **Polling path (OrderbookIngestionService)**  
   Used by unified collection and orderbook snapshot script.  
   - Market list comes from DB: `_get_active_markets()` / `_get_tier1_markets()` etc. return `(m.id, o.id, o.clob_token_id)` from `markets` / `outcomes`.  
   - `ingest_snapshot(market_id, clob_token_id)` receives **DB market id** (`m.id`).  
   - CLOB client builds `OrderbookSnapshot(market_id=market_id, ...)` with that same id.  
   - Outcome is resolved to DB outcome id via `get_by_clob_token_id` before insert.  
   - **Result:** Inserts use valid `markets.id` and `outcomes.id` → no FK violation.

2. **Streaming path (OrderbookStreamingService)**  
   Used when orderbook streaming is enabled (trading loop, agent 06, etc.).  
   - Snapshots come from **WebSocket** messages.  
   - `_parse_orderbook_data(data)` sets `market_id = data.get("market")` and `outcome_id = data.get("asset_id")`.  
   - Polymarket WebSocket uses **condition_id** (e.g. `0x5346...`) as `"market"` and **token_id** as `"asset_id"`.  
   - `_store_snapshot(snapshot)` persists that snapshot **without** resolving condition_id → DB market id or token_id → DB outcome id.  
   - **Result:** Inserts use `market_id = 0x...` (condition_id) and token_id as outcome_id.  
   - `markets.id` is numeric (or at least not condition_id in this deployment), so **market_id is not present in table "markets"** → FK violation.  
   - Same for `outcomes.id` if outcome_id is stored as token_id.

So the **critical path** is the **streaming path**: it writes raw WebSocket identifiers (condition_id, token_id) into columns that have FKs to `markets.id` and `outcomes.id`.

---

## Data Model Reminder

- `orderbook_snapshots.market_id` → `REFERENCES markets(id) ON DELETE CASCADE`
- `orderbook_snapshots.outcome_id` → `REFERENCES outcomes(id) ON DELETE CASCADE`
- `markets.id` is the primary key (numeric in current schema); `markets.condition_id` is a separate column for Gamma/CLOB condition id.
- Outcomes are identified in DB by `outcomes.id`; CLOB uses `clob_token_id` (token_id) per outcome.

---

## Fix (Implemented)

**OrderbookStreamingService** must resolve WebSocket identifiers to DB ids before insert:

1. **Market:** Resolve `snapshot.market_id` (condition_id from WebSocket) to DB market id:  
   - Query `markets` where `id = snapshot.market_id` OR `condition_id = snapshot.market_id`.  
   - If no row → skip persist (log debug).  
   - If row → use `market.id` as `market_id` for the snapshot.

2. **Outcome:** Resolve `snapshot.outcome_id` (token_id from WebSocket) to DB outcome id:  
   - Use existing `OutcomeRepository.get_by_clob_token_id(snapshot.outcome_id)`.  
   - If not found or outcome’s `market_id` != resolved market id → skip persist (log debug).  
   - If found → use `outcome.id` as `outcome_id` for the snapshot.

3. **Persist:** Build snapshot with `market_id=db_market_id`, `outcome_id=db_outcome_id` and call `repo.create(snapshot)` in the same session used for resolution.

This matches the pattern already used in **OrderbookIngestionService** (resolve outcome by clob_token_id, use DB market id from caller). Streaming now only inserts when both FKs exist, and uses the same identifier space as the rest of the app.

---

## Other Log Messages

- **Connection reset by peer / unexpected EOF on client with open transaction**  
  Consistent with a client (app process) hitting the FK error, the transaction entering an aborted state, and the connection being closed (or the process exiting) before `ROLLBACK`.  
  Fixing the FK violations should prevent the initial error and thus reduce these follow-on messages.

---

## Files Touched

- `src/polytrader/data/ingestion/orderbook_streaming.py`: resolve condition_id → market id and token_id → outcome id in `_store_snapshot` before `repo.create(snapshot)`.
