# Market identity: slug vs ID

**Canonical source of truth:** The **market repository** (storage layer). Resolve markets by slug or by a single chosen id type (numeric or condition_id), not mixed.

## Same slug, two IDs

Polymarket can expose the same logical market under two identifier schemes:

- **Long hex** (e.g. condition_id): `0x0e25020cc4e4cabd549d7bed48b794cecf1138c33185df8f529826f9b42fec29`
- **Numeric id** (e.g. Gamma API): `1153988`

Gamma API also exposes the same market via two endpoints with different numeric ID fields: `/events` returns `event_id`, `/markets` returns `id`. The same slug can appear as `event_id = 111` in one response and `id = 222` in another. We keep **one row per slug** and one canonical `markets.id` (we prefer `id` from `/markets` when parsing so the same slug consistently yields the same PK).

Discovery/ingestion may receive the same human-readable **slug** with different IDs over time or from different endpoints. The market repository handles this by:

- Looking up by slug; if a row exists with that slug but a different `id`, it logs `market_slug_exists_different_id` (WARNING), stores the incoming id as an **alias** in `market_aliases`, and updates the existing row (existing id stays the PK). This is **expected** when both Gamma `/events` and `/markets` are used.
- **`get(market_id)`** resolves any known alias: it looks up by primary key first, then by `market_aliases.alias_id`, then (for hex ids) by `markets.condition_id`. Callers can pass either the canonical id or an alternate (event_id, condition_id) and get the same market row.
- Treating the repository as the single source of truth for “which market is this?”.

## Market ID resolution contract (DB and Gamma boundary)

1. **DB and Gamma use numeric `markets.id` only.** All tables with a `market_id` foreign key to `markets.id` must store the canonical numeric id. Wire/API identifiers (condition_id `0x...`, slug) must not be persisted as `market_id` in orderbook_snapshots, outcomes, positions, signals, etc.
2. **External identifiers must be resolved at service entry.** Any code path that receives a market identifier from an external source (broker API, WebSocket, HTTP, CLOB) must resolve it to the numeric DB id before creating or updating rows. Use `MarketRepository.resolve_to_db_market_id(wire_id)` (on a repo instance with an active session): it returns the numeric id when the market exists and is canonicalized, and `None` when the id is condition_id but not yet canonicalized or when the market is not found.
3. **Entry points that resolve:** Orderbook ingestion (ingest_snapshot, ingest_snapshots_bulk), orderbook streaming (_store_snapshot), intelligence collector (_collect_orderbook), resolution monitor (_resolve_to_numeric_market_id), position sync (sync_positions_from_broker), and **RealtimeIngestionService** (_handle_price_update, _handle_orderbook_update) for subscription heartbeat subscription_id alignment all resolve wire ids via the shared resolver or equivalent before writing. Repositories enforce defense-in-depth (e.g. OrderbookSnapshotRepository.create and bulk_create reject `market_id` that looks like `0x...`).

## Rules for code

- **Signals, execution, analytics:** Always resolve market via the repository (by slug or by the same id type). Do not mix condition_id in one place and numeric id in another.
- **New code:** Prefer resolving by slug when the source is human-readable; prefer a single id type (e.g. numeric) when keying by ID, and get that ID from the repo after resolution. For writes, use `resolve_to_db_market_id` when the source is wire/API/WebSocket.

See [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-006 for full context.
