# Plan: Scalable root-cause fix for FK violation and condition_id errors

**Goal:** Fix `market_upsert_failed` (ForeignKeyViolation) and `orderbook_ingestion_failed` (ValueError: market_id must be DB market id) in a way that scales across **all services** that touch market identity or write to market_id FK tables.

---

## 1. Principles for scalable fix

- **Single contract:** Any code that writes to a table with `market_id` FK (orderbook_snapshots, outcomes, ohlcv_bars, signals, etc.) must use **DB market_id (numeric)**. Wire/API identifiers (condition_id, slug) must be resolved in one place before writes.
- **Enforce at the boundary:** Repositories that accept `market_id` for writes should reject or normalize at entry so no caller can accidentally pass condition_id and get a late FK/ValueError.
- **One resolver, many callers:** Centralize "wire id → DB market_id" so every service (data ingestion, streaming, collector, realtime, backtest, APIs) uses the same rule and the same helper.

---

## 2. Root causes (recap)

| Issue | Where | Cause |
|-------|--------|--------|
| **market_upsert_failed** (ForeignKeyViolation) | `MarketRepository._canonicalize_market_id_to_numeric` | `UPDATE markets SET id = temp` runs **before** child tables are updated; `outcomes.market_id = old` then references a non-existent `markets.id`. |
| **orderbook_ingestion_failed** (ValueError) | `OrderbookSnapshotRepository.create` | Caller passes `snapshot.market_id` that looks like condition_id (0x...). Happens when `get_by_condition_id` returns a row whose **PK is still hex** (not yet canonicalized), and that id is used for the snapshot. |

---

## 3. Scalable fix components

### 3.1 Centralized resolver (new shared helper)

**Add a single place** that turns any "wire" market identifier into a **numeric DB market_id** suitable for FK writes:

- **Location:** Either `MarketRepository.resolve_to_db_market_id(session, wire_id: str) -> Optional[str]` or a small module used by both repo and services (e.g. `data/storage/market_id_resolver.py` or on `MarketRepository`).
- **Behavior:**
  - If `wire_id` is already numeric (and not 0x / slug), return it (optionally validate existence).
  - If `wire_id` looks like condition_id (0x...): call `get_by_condition_id(wire_id)`; if row exists and **row.id is not hex** (i.e. canonical), return `row.id`; else return `None` (market not yet canonicalized or not found).
  - If `wire_id` looks like slug: resolve by slug and return numeric id or None.
- **Usage:** All services that build snapshots or rows with `market_id` from wire/API/WebSocket should call this **before** writing. Existing logic in `resolution_monitor._resolve_to_numeric_market_id` already follows this pattern; extract or mirror it so one implementation is used everywhere.

**Services that must use the resolver when their market_id comes from wire/API/WebSocket:**

- `OrderbookIngestionService.ingest_snapshot` and `ingest_snapshots_bulk`
- `OrderbookStreamingService._store_snapshot` (already resolves; ensure it uses the same rule: if resolved row.id is hex, skip store)
- `RealtimeIngestionService` (orderbook handler passes message market_id into ingest_snapshot — ingestion service applies resolver)
- `collector._collect_orderbook` (if market_id in the loop can ever be condition_id; ensure it uses DB-derived id or resolver)
- Any other code that constructs `OrderbookSnapshot` or writes to `orderbook_snapshots` / `ohlcv_bars` / signals / etc. with an id that might be condition_id

### 3.2 Repository-layer enforcement

- **OrderbookSnapshotRepository**
  - `create(snapshot)`: Already raises ValueError if `snapshot.market_id` looks like condition_id. Keep.
  - `bulk_create(snapshots)`: Add the same check: for each snapshot, if `market_id` looks like 0x..., either (a) skip that snapshot and log, or (b) raise. Prefer (a) so one bad id does not block the batch. Optionally run resolver in bulk (resolve each market_id to DB id and overwrite before insert) so callers can pass wire ids and repo normalizes.
- **Other repos with market_id FK (optional but recommended):** OHLCVRepository, SignalRepository, and any other create/bulk_create that takes `market_id` can add a lightweight check: if value looks like condition_id (0x...), reject or resolve. That way no future service can accidentally pass condition_id and get a DB FK error instead of a clear app error.

### 3.3 Canonicalize: fix FK order (all services benefit)

- **Migration:** Make FK constraints to `markets(id)` **DEFERRABLE INITIALLY DEFERRED** for at least `outcomes`, and ideally all tables in `MarketRepository._TABLES_WITH_MARKET_ID_FK` (orderbook_snapshots, ohlcv_bars, orders, positions, trades, signals, etc.). Use existing migration pattern; confirm constraint names from schema.
- **Code:** In `_canonicalize_market_id_to_numeric`:
  - At start: `SET CONSTRAINTS ALL DEFERRED` (or list the relevant FKs).
  - **Reorder:** (1) Update all child tables `SET fk_col = :temp WHERE fk_col = :old`; (2) `UPDATE markets SET id = :temp WHERE id = :old`; (3) `UPDATE markets SET id = :new_id, ... WHERE id = :temp`; (4) Update all child tables `SET fk_col = :new_id WHERE fk_col = :temp`.
  - So any service that triggers upsert (discovery, sync, etc.) will no longer hit the FK violation when a market is canonicalized.

### 3.4 Orderbook ingestion (use resolver + hex check)

- In `OrderbookIngestionService.ingest_snapshot`: After resolving via `get_by_condition_id` (when input is 0x...), if `db_market.id` is still hex, **do not** use it for the snapshot; return `"error"` and log (e.g. `orderbook_market_not_canonicalized`). Only set `db_market_id = db_market.id` when it is not hex. Prefer calling the shared **resolve_to_db_market_id** so the rule lives in one place.
- In `ingest_snapshots_bulk`: Resolve each `market_id` via the shared resolver before building/fetching snapshots; skip pairs where resolver returns None. That way bulk path never passes condition_id or hex into the repo.

---

## 4. Services and tables to align

| Layer | Service / module | Action |
|-------|-------------------|--------|
| Data ingestion | `orderbook_ingestion.py` | Use shared resolver; skip when resolved id is hex. |
| Data ingestion | `orderbook_streaming.py` | Already resolves; ensure when resolved row.id is hex, skip store (same rule as resolver). |
| Data ingestion | `market_discovery.py` | No change to call sites; canonicalize fix in repo fixes upsert. |
| Data ingestion | `realtime_ingestion.py` | Passes market_id to ingest_snapshot; resolution inside ingestion is enough. |
| Data intelligence | `collector.py` | Ensure market_id in loop is DB-derived (from DB query) or run through resolver before orderbook_repo.create. |
| Execution | `resolution_monitor.py` | Already has _resolve_to_numeric_market_id; consider switching to shared resolver. |
| Signals / backtest / API | All readers of orderbook/markets | Typically use DB-loaded data (market_id already numeric). Any path that builds snapshots from external ids should use resolver. |
| Repositories | `OrderbookSnapshotRepository` | create (keep); bulk_create (validate or resolve). |
| Repositories | `MarketRepository` | Add resolve_to_db_market_id; fix canonicalize order + deferrable. |

---

## 5. Implementation order

1. **Migration:** Add DEFERRABLE for outcomes (and other market_id FKs as needed).
2. **MarketRepository:** Implement `resolve_to_db_market_id` (or equivalent); reorder `_canonicalize_market_id_to_numeric` and add SET CONSTRAINTS DEFERRED.
3. **OrderbookIngestionService:** Use resolver in ingest_snapshot and ingest_snapshots_bulk; when resolver returns None or id is hex, skip and return "error" / skip item.
4. **OrderbookSnapshotRepository.bulk_create:** Validate market_id (reject or skip hex); optionally resolve in bulk.
5. **OrderbookStreamingService._store_snapshot:** If resolved market row has id hex, skip store (align with resolver contract).
6. **Collector:** Confirm market_id source; if it can be condition_id, run through resolver before create.
7. **Tests:** Unit tests for resolver (hex → None when row.id is hex, numeric when canonical); canonicalize with child rows; ingest_snapshot when id is hex.
8. **Docs:** Update ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md and MASTER_ISSUE_LIST.md; add short note in MARKET_IDENTITY.md that all writers must use DB market_id and the shared resolver when source is wire.

---

## 6. Files to touch (summary)

| File | Change |
|------|--------|
| New migration | DEFERRABLE INITIALLY DEFERRED for outcomes (and other market_id FKs). |
| `market_repository.py` | `resolve_to_db_market_id`; canonicalize reorder + SET CONSTRAINTS DEFERRED; optional bulk_create validation. |
| `orderbook_ingestion.py` | Use resolver; skip when id is hex in ingest_snapshot; resolve in ingest_snapshots_bulk. |
| `orderbook_streaming.py` | Skip store when resolved market.id is hex. |
| `collector.py` | Use resolver for market_id before orderbook_repo.create if source can be condition_id. |
| Tests | Resolver, canonicalize with children, ingest_snapshot hex id. |
| Docs | ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md, MASTER_ISSUE_LIST.md, MARKET_IDENTITY.md. |

This keeps the fix at the **repository and shared-resolver level** so every current and future service that writes market_id is either forced to pass numeric id (repo rejects hex) or uses the same resolver and never writes condition_id.
