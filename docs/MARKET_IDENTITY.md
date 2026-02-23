# Market identity: slug vs ID

**Canonical source of truth:** The **market repository** (storage layer). Resolve markets by slug or by a single chosen id type (numeric or condition_id), not mixed.

## Same slug, two IDs

Polymarket can expose the same logical market under two identifier schemes:

- **Long hex** (e.g. condition_id): `0x0e25020cc4e4cabd549d7bed48b794cecf1138c33185df8f529826f9b42fec29`
- **Numeric id** (e.g. Gamma API): `1153988`

Gamma API also exposes the same market via two endpoints with different numeric ID fields: `/events` returns `event_id`, `/markets` returns `id`. The same slug can appear as `event_id = 111` in one response and `id = 222` in another. We keep **one row per slug** and one canonical `markets.id` (we prefer `id` from `/markets` when parsing so the same slug consistently yields the same PK).

Discovery/ingestion may receive the same human-readable **slug** with different IDs over time or from different endpoints. The market repository handles this by:

- Looking up by slug; if a row exists with that slug but a different `id`, it logs `market_slug_exists_different_id` (WARNING) and updates the existing row (existing id stays the PK). This is **expected** when both Gamma `/events` and `/markets` are used.
- Treating the repository as the single source of truth for “which market is this?”.

## Rules for code

- **Signals, execution, analytics:** Always resolve market via the repository (by slug or by the same id type). Do not mix condition_id in one place and numeric id in another.
- **New code:** Prefer resolving by slug when the source is human-readable; prefer a single id type (e.g. numeric) when keying by ID, and get that ID from the repo after resolution.

See [ARCHITECTURE.md](../ARCHITECTURE.md) DECISION-006 for full context.
