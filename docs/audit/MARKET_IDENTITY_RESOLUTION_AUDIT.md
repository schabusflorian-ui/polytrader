# Market identity resolution audit

**Date:** 2026-02-22  
**Context:** Per ARCHITECTURE.md DECISION-006 and [MARKET_IDENTITY.md](../MARKET_IDENTITY.md), the canonical source of truth for market identity is the repository; resolve by slug or by a single id type, not mixed.

## Scope

Signals, execution, and analytics: how each resolves or uses market id/slug.

## Findings

| Layer | Resolution / usage | Status |
|-------|--------------------|--------|
| **Execution** | `ResolutionMonitor._resolve_to_numeric_market_id`: when input looks like a slug (contains `-`), looks up by slug via `MarketRepository.get_by_slug` and returns numeric `db_market.id`. Rejects condition_id (`0x...`). | OK — resolves via repo. |
| **Signals** | Markets supplied by orchestration (trading loop, `MarketTasks`, `SignalPipeline`, `ArbitrageHandler`). These load markets via `MarketRepository` / DB. Signal engine and strategies use `market.id` from those `Market` objects. | OK — id comes from repo-backed source. |
| **Analytics** | Use `market_id` from DB (e.g. `markets.id` in SQL, context storage, token_resolver mapping `clob_token_id` → `market_id` via outcomes/markets tables). No direct slug resolution; ids come from stored data. | OK — ids from repo/DB. |

## Recommendation

- **Keep current behavior:** Execution explicitly resolves slug → numeric via repo; signals and analytics consume ids from repo-backed flows.
- **New code:** When accepting external input that might be slug or id, resolve via repository (by slug or by id) and use the returned id consistently. See [MARKET_IDENTITY.md](../MARKET_IDENTITY.md).

## Re-audit

Re-check if new components are added that accept market identifiers from external APIs or user input; ensure they resolve via repository before use.
