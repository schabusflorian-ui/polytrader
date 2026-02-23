# Slug/ID reconciliation — root cause and fix

**Date:** 2026-02-22  
**Related:** `market_slug_exists_different_id` warnings, [ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md](ORDERBOOK_FK_VIOLATION_ROOT_CAUSE.md) §4, [MARKET_IDENTITY.md](../MARKET_IDENTITY.md), ARCHITECTURE DECISION-006.

## Root cause

- **Gamma API** exposes the same logical market via two endpoints with different numeric ID fields:
  - `/events` (used by `get_markets()` for non-open): returns `event_id`.
  - `/markets` (used by `get_active_markets()` for open): returns `id`.
- The same slug can therefore appear as `event_id = 111` in one response and `id = 222` in another.
- **Parse** used `data.get("id") or data.get("event_id") or data.get("market_id")`, so the same slug could yield different PKs depending on which payload was parsed.
- **Discovery** uses both endpoints, so over time the same slug was seen with both IDs; **repository** keeps one row per slug (first-seen id as PK) and logs `market_slug_exists_different_id` when the incoming id differs.
- **sync_market** used get+update/create instead of upsert, so it could hit UNIQUE(slug) when the market already existed under a different id.

## Fixes implemented

1. **Canonical ID in parse_market** (`GammaClient.parse_market`): Prefer `id` then `market_id` then `event_id` so the same slug consistently yields the same PK when the API sends both.
2. **sync_market use upsert** (`MarketDiscoveryService.sync_market`): Replace get+update/create with `market_repo.upsert(market)`; sync outcomes using the returned canonical `db_market.id` so FKs stay correct when slug reconciliation keeps an existing row.
3. **Documentation**: [MARKET_IDENTITY.md](../MARKET_IDENTITY.md) and ARCHITECTURE DECISION-006 updated to describe Gamma /events vs /markets and that `market_slug_exists_different_id` is expected when both endpoints are used.

## Optional (not implemented)

- **Alias table**: Store alternate IDs when reconciling by slug so `get(alternate_id)` returns the same market. Deferred; callers can use `get_by_slug` or `get_by_condition_id` when they have the other identifier.
