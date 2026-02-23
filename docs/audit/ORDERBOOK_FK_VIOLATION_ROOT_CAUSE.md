# Orderbook FK Violation — Deep-Dive Root Cause

**Date:** 2026-02-22  
**Issue:** `orderbook_ingestion_failed` with `ForeignKeyViolation`: `Key (market_id)=(0x...) is not present in table "markets"`.  
**Related:** `market_slug_exists_different_id` warnings (same slug, different id).

---

## 1. Schema and Intended Identity

- **`markets.id`** (PK): `VARCHAR(255)`. Intended to be the **numeric** Gamma API id (e.g. `1153988`). See migration 001; migration 035 adds a separate column.
- **`markets.condition_id`**: `VARCHAR(255)`. Ethereum condition id (hex, e.g. `0x0e25020c...`). Used for OHLCV/CLOB matching, not as primary key.
- **`orderbook_snapshots.market_id`**: FK → `markets.id`. So every inserted snapshot must use a value that exists in `markets.id`.

Polymarket exposes the same logical market under two identifier schemes (ARCHITECTURE DECISION-006, MARKET_IDENTITY.md):

| Scheme    | Example        | Where used                    |
|----------|----------------|--------------------------------|
| Numeric  | `1153988`      | Gamma API `id`, DB `markets.id` |
| Hex      | `0x0e25020c...`| CLOB/WebSocket `market`, `condition_id` |

The repository is the source of truth: **`markets.id` is numeric**; condition_id is stored in `markets.condition_id` for lookups.

---

## 2. Where `market_id` Comes From in Each Path

### 2.1 Market discovery (writes to `markets`)

- **Source:** Gamma API `data.get("id")` or `data.get("event_id")` or `data.get("market_id")` → **numeric**.
- **GammaClient.parse_market()** sets `market.id = market_id` (numeric) and `market.condition_id = data.get("conditionId")` (hex).
- **MarketRepository.upsert()** rejects condition_id as primary key (`_validate_market_id(market.id)`); only numeric id is written as `markets.id`.
- **Result:** DB has `markets.id` = numeric, `markets.condition_id` = hex (when present).

### 2.2 Snapshot / unified collection (writes to `orderbook_snapshots`)

- **Source:** `_get_active_markets()` → SQL `SELECT m.id, o.id as outcome_id, o.clob_token_id FROM markets m JOIN outcomes o ...` → **`row.id` = `m.id`** (numeric).
- **Flow:** `ingest_snapshot(market_id, clob_token_id)` with `market_id` = numeric. CLOB client `_parse_orderbook` uses the **passed-in** `market_id` for the snapshot. Insert uses that → **consistent** with `markets.id`.

### 2.3 Realtime ingestion (WebSocket → orderbook snapshot insert)

- **Subscription:** Started with `market_outcomes = [(m.id, clob_token_id), ...]` from `_get_active_markets()` → we **subscribe** with **numeric** `market_id`.
- **Incoming message:** Polymarket WebSocket sends payload with `market` or `condition_id` = **hex** (see websocket_client: “Polymarket may send market as condition_id (0x...) while we register with numeric market_id”).
- **Parsing:** `parse_orderbook_message(data)` returns `market_id = data.get("market") or data.get("condition_id")` → **hex** from the message.
- **Persistence:** We call `ingestion_service.ingest_snapshot(market_id, outcome_id)` with this **message-derived** `market_id` (hex). We do **not** use the subscription’s numeric id.
- **Result:** Snapshot is built with `market_id` = hex; insert uses that → **FK violation** (no row has `markets.id` = hex).

### 2.4 Orderbook streaming service

- **Source:** `_parse_orderbook_data(data)` sets `market_id = data.get("market")` → from WebSocket message, typically **hex**.
- **Persistence:** `_store_snapshot(snapshot)` → `repo.create(snapshot)` with no resolution of `market_id` or `outcome_id`.
- **Result:** Insert with **hex** `market_id` (and raw token outcome_id) → **FK violation** (and possible outcome_id FK violation).

---

## 3. Root Cause (Concise)

- **Snapshot/unified path:** Uses DB-derived numeric `market_id` → FK satisfied.
- **Realtime path:** Uses **message-derived** `market_id` (condition_id hex) when calling `ingest_snapshot`; snapshot is written with that hex → `markets.id` is numeric → **FK violation**.
- **Streaming path:** Builds snapshot from message and inserts **without** resolving `market_id` (or outcome_id) → same FK failure.

So the root cause is **using the wire’s market identifier (condition_id) as `orderbook_snapshots.market_id`** on paths that persist WebSocket data, while the DB constraint expects **repository identity** (`markets.id` = numeric).

---

## 4. Why `market_slug_exists_different_id` Appears

- **MarketRepository.upsert()** and **get_or_create()**: When inserting/updating by slug, if a row already exists with that slug but a **different** `id`, the repo logs `market_slug_exists_different_id` and updates the existing row (existing_id stays the PK).
- That “different id” is typically **numeric vs numeric** (e.g. relisted market with new Gamma id), not hex vs numeric. So this warning is about **slug uniqueness and id reconciliation**, not the orderbook FK. It does show that the same slug can appear with different ids and that the repo keeps one canonical row (by existing id).

---

## 5. Data Flow Summary

```
Discovery (Gamma)     → markets.id = numeric, markets.condition_id = hex
Unified snapshot      → _get_active_markets() → m.id (numeric) → ingest_snapshot(numeric, token) → OK
Realtime WebSocket    → message market = condition_id (hex) → parse → ingest_snapshot(hex, token) → INSERT hex → FK FAIL
Orderbook streaming   → message market = condition_id (hex) → _store_snapshot(hex, token) → INSERT hex → FK FAIL
```

---

## 6. Fix Direction

Before writing an orderbook snapshot, **resolve the incoming market identifier to `markets.id`**:

1. **OrderbookIngestionService.ingest_snapshot(market_id, outcome_id)**  
   - If `market_id` looks like condition_id (e.g. `0x...`), resolve to DB market id (e.g. lookup by `markets.condition_id`), then use that for the snapshot and insert.  
   - If `market_id` is already numeric, optionally validate existence or use as-is.  
   - Keeps snapshot/unified behavior correct and fixes realtime (and any caller passing condition_id).

2. **OrderbookStreamingService**  
   - Before `_store_snapshot(snapshot)`, resolve `snapshot.market_id` (and `snapshot.outcome_id` if needed) to DB ids; set the snapshot’s `market_id`/`outcome_id` to those resolved values so `repo.create(snapshot)` satisfies FKs.

**Repository support:** Resolution “condition_id → markets.id” requires a lookup by `markets.condition_id`. Code (e.g. `market_filter.py`) expects `MarketRepository.get_by_condition_id(condition_id)`. If that method does not exist yet, add it (e.g. `WHERE condition_id = :cid`) and use it in ingestion and streaming so all orderbook writes use canonical `markets.id`.

### Recommended implementation order

1. **Add `MarketRepository.get_by_condition_id(condition_id: str) -> Optional[MarketModel]`**  
   Query `WHERE condition_id = :cid`; return the row so callers can use `db_market.id` for FK writes.

2. **In `OrderbookIngestionService.ingest_snapshot`:**  
   - If `market_id.startswith("0x")` (or otherwise looks like condition_id), call `market_repo.get_by_condition_id(market_id)`; if found, set `db_market_id = db_market.id` and use it for the snapshot (and for CLOB `get_orderbook` if the API accepts both; otherwise keep using condition_id for the CLOB call but **write** `db_market_id` to the snapshot).  
   - If not found, skip insert (or log and return "error") to avoid FK violation.  
   - If `market_id` is not condition_id, use as-is (current behavior for snapshot collection).

3. **`OrderbookStreamingService._store_snapshot`:** Already resolves: queries `MarketModel` by `id` or `condition_id`, resolves outcome via `OutcomeRepository.get_by_clob_token_id`, then `model_copy(update={"market_id": db_market_id, "outcome_id": db_outcome_id})` before `repo.create`. No code change needed (implemented previously).

4. **Realtime path:** No change required at the caller; resolution inside `ingest_snapshot` fixes the FK when realtime passes condition_id from the message.

---

## 7. References

- `docs/MARKET_IDENTITY.md` — slug vs id, same slug two ids.
- `docs/audit/MARKET_IDENTITY_RESOLUTION_AUDIT.md` — resolution by layer.
- Migration 001 — `markets.id` PK, `orderbook_snapshots.market_id` FK.
- Migration 035 — `markets.condition_id` column.
- `gamma_client.parse_market` — `market.id` = numeric, `condition_id` separate.
- `core/price_message_parsing.parse_orderbook_message` — `market_id` from `market` or `condition_id` (wire).
- `data/ingestion/realtime_ingestion.py` — orderbook handler calls `ingest_snapshot(market_id, outcome_id)` with parsed message ids.
- `data/ingestion/orderbook_streaming.py` — `_parse_orderbook_data`, `_store_snapshot` (already resolves market/outcome before insert).

---

## 8. Implementation (2026-02-22)

- **MarketRepository:** Added `get_by_condition_id(condition_id: str) -> Optional[MarketModel]` (query by `markets.condition_id`).
- **OrderbookIngestionService.ingest_snapshot:** When `market_id` looks like condition_id (`0x...`), resolve via `get_by_condition_id`; use returned `db_market.id` as `db_market_id` for the snapshot. CLOB `get_orderbook` still called with original `market_id` (API accepts condition_id). Snapshot written with `model_copy(update={"market_id": db_market_id, "outcome_id": db_outcome_id})` so insert satisfies FK.
- **OrderbookStreamingService:** No change; `_store_snapshot` already resolves market (id or condition_id) and outcome (clob_token_id) and creates a resolved snapshot before `repo.create`.

---

## 9. Root cause fix and data completeness

**Is this a root cause fix?** Yes. The failure was due to using the wire’s market identifier (condition_id hex) as `orderbook_snapshots.market_id` while the FK references `markets.id` (numeric). The fix resolves condition_id → `markets.id` and writes the snapshot with that id, so the FK is satisfied by design. We are not papering over the error (e.g. by disabling the constraint or swallowing the exception).

**Do we get all the required data?** We get all orderbook data that we can legally persist:

- **When resolution succeeds:** Market exists in DB and has `markets.condition_id` set (e.g. from Gamma `conditionId`). We resolve, write the snapshot, and satisfy FKs. Full data for those markets.
- **When resolution fails:** If the WebSocket sends a condition_id that is not in `markets.condition_id` for any row, we skip the insert (return `"error"` / log and don’t store). That happens when:
  1. The market was never discovered, or
  2. The market is in DB but `condition_id` is NULL (Gamma didn’t return it, or it wasn’t backfilled).

So we do **not** persist orderbook for markets we don’t know (correct) or for markets we know only by numeric id without `condition_id` (avoids FK violation; we’d need to backfill `condition_id` to capture those). Discovery sets `condition_id` from Gamma when the API returns it; scripts like `fix_market_id_mismatch.py` / `resync_condition_id_markets.py` and discovery’s “prioritize markets missing condition_id” help populate missing `condition_id`. Once a market has `condition_id` set, we get all subsequent orderbook updates for it. No data is dropped for markets that are in DB with `condition_id` populated.

---

## 10. Scalable fix (unified plan, 2026-02-23)

- **Canonicalize:** `_canonicalize_market_id_to_numeric` was rewritten to **INSERT** new row (id=new_id, condition_id=old), **UPDATE** all child tables (from `_TABLES_WITH_MARKET_ID_FK`) from old→new_id, **DELETE** old row. No temp-id swap and no DEFERRABLE migration; avoids `outcomes_market_id_fkey` violation.
- **Shared resolver:** `MarketRepository.resolve_to_db_market_id(wire_id)` returns numeric DB id when the market exists and is canonicalized, and `None` when wire_id is condition_id but not yet canonicalized or not found. All writers use this (or equivalent) before persisting `market_id`.
- **Writers:** Orderbook ingestion (ingest_snapshot, ingest_snapshots_bulk), orderbook streaming (_store_snapshot; skip when resolved row.id is hex), intelligence collector (_collect_orderbook), resolution monitor (_resolve_to_numeric_market_id), and position sync (sync_positions_from_broker) resolve wire ids before writes.
- **Repository enforcement:** OrderbookSnapshotRepository.create and bulk_create reject/skip `market_id` that looks like `0x...`; PositionRepository.create_or_update raises if `market_id` is condition_id.
- **Docs:** MARKET_IDENTITY.md “Market ID resolution contract”; ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md (this section); MASTER_ISSUE_LIST changelog.
