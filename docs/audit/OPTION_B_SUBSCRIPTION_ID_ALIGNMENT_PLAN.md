# Option B: Subscription ID alignment — investigation and implementation plan

**Goal:** Fix paper-trading `subscription_health_check` 100% stale by ensuring the same **market_id** (and outcome_id) format is used at **register** and in **record_message**, so heartbeats stay fresh when realtime arbitrage is enabled.

**Context:** [TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md](TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md). Option A is disabling realtime arbitrage on the loop; Option B is fixing ID alignment so the loop can keep arbitrage without stale warnings.

---

## 1. Investigation summary

### 1.1 Data flow

| Step | Component | market_id source | outcome_id source | subscription_id format |
|------|-----------|------------------|-------------------|-------------------------|
| **Register** | ArbitrageHandler → RealtimeIngestionService.start(market_outcomes) | `market.id` from DB (numeric, from MarketFilter) | `outcome.clob_token_id` from DB | `price:{market_id}:{outcome_id}` e.g. `price:1349991:12345` |
| **WebSocket subscribe** | RealtimeIngestionService → websocket_client.subscribe_price(market_id, outcome_id) | Same as register (numeric) | Same (clob_token_id) | Polymarket API receives `assets_ids` (tokens); server may echo back with `market` or `condition_id` in payloads |
| **Record (price)** | _handle_price_update(data) → parse_price_message(data) | `data.get("market")` or `data.get("condition_id")` | `data.get("asset")` \| `asset_id` \| `token_id` | `price:{market_id}:{outcome_id}` — **market_id here is whatever Polymarket sent** (often condition_id hex) |
| **Record (orderbook)** | _handle_orderbook_update(data) → parse_orderbook_message(data) | Same as price | Same as price | `orderbook:{market_id}:{outcome_id}` — same mismatch risk |

So at **register** we use **numeric** `market.id`. At **record_message** we use **raw** `market_id` from the payload, which Polymarket often sends as **condition_id** (`0x...`). Subscription IDs therefore differ → the 32 registered IDs never receive `record_message` → 100% stale.

### 1.2 Existing resolution contract

- **MarketRepository.resolve_to_db_market_id(wire_id)** (with active session):
  - Returns **numeric** DB id when the market exists and is canonicalized.
  - For `wire_id` already numeric, returns it as-is (or validates).
  - For `wire_id` starting with `0x`, resolves via `market_aliases` or `markets.condition_id`; returns `None` if not found or row not yet canonicalized.
- Used already at: orderbook ingestion, orderbook streaming, intelligence collector, resolution monitor, position sync. See [MARKET_IDENTITY.md](../MARKET_IDENTITY.md).

### 1.3 Outcome ID

- Register and parse_* both use **CLOB token_id** (asset / asset_id / token_id). M017 fixed orderbook to use the same fallbacks as price, so outcome_id alignment is already in place. No change needed for outcome_id unless production logs show otherwise.

### 1.4 Confirming the hypothesis (optional)

Before or in parallel with implementation:

1. Set **LOG_LEVEL=DEBUG** for `polytrader.data.ingestion` on the paper-trading service.
2. Look for:
   - **subscription_ids_registered** — sample of registered IDs (should show numeric market_id).
   - **heartbeat_auto_registered** — when a message arrives for an unregistered sub_id. If many, compare those sub_ids with the registered sample; expect `price:0x...:token` vs registered `price:1349991:token`.
3. Optionally log one sample payload (market/condition_id, asset/asset_id) in _handle_price_update to confirm Polymarket sends condition_id.

---

## 2. Design: normalize at record_message

- **Principle:** Use the **same** subscription_id format at register and record_message. Register already uses **numeric** market_id (from DB). So we **normalize** the wire market_id to numeric in the **record_message path** before building `sub_id`.
- **Where:** In RealtimeIngestionService, in both `_handle_price_update` and `_handle_orderbook_update`, after parsing:
  1. Parse as today: `(market_id, outcome_id, ...) = parse_price_message(data)` or `parse_orderbook_message(data)`.
  2. **Normalize market_id:** If `market_id` looks like condition_id (`0x...`), call `MarketRepository.resolve_to_db_market_id(market_id)` (with a sync session); use the returned numeric id for building sub_id. If already numeric, use as-is. **Cache** the result (wire_id → numeric) to avoid a DB round-trip on every message (bounded cache, e.g. max 1000 entries, TTL optional).
  3. If wire_id was `0x` and resolver returned **None** (market not in DB or not canonicalized): **do not** call `record_message` for that payload (or we’d auto-register a new id and the 32 registered would still be stale). Log DEBUG (e.g. `heartbeat_skip_unresolved_market`, wire_id=...).
  4. Build `sub_id = f"{stream_type}:{normalized_market_id}:{outcome_id}"` and call `self.monitor.record_message(stream_type, sub_id)`.

- **Session:** RealtimeIngestionService has `self.database`. Use `with self.database.session() as session:` and `MarketRepository(session).resolve_to_db_market_id(market_id)`. Sync session is fine; the handler can be async but the resolution is a quick lookup.
- **Caching:** In-memory dict `_market_id_resolve_cache: dict[str, str]` (wire_id → numeric). Max size (e.g. 1000); on full, evict oldest or clear. Optional: cache None results (wire_id → "None") so we don’t hammer DB for unknown 0x; then skip record_message and log debug once per wire_id.
- **Edge cases:**
  - **Missing market_id or outcome_id after parse:** Keep current behavior (skip record_message / subscription_heartbeat_skipped).
  - **Numeric wire market_id:** Resolver returns it as-is; no extra DB cost if we short-circuit when not `0x`.
  - **Outcome_id format:** No change; already aligned by M017.

---

## 3. Implementation plan

### Phase 1 — Normalization helper and cache (RealtimeIngestionService)

| # | Task | Details |
|---|------|--------|
| 1.1 | Add optional resolve cache on RealtimeIngestionService | `_market_id_resolve_cache: dict[str, str]`, max size 1000; helper `_normalize_market_id_for_heartbeat(self, market_id: Optional[str]) -> Optional[str]`: if not market_id or not `str(market_id).strip().lower().startswith("0x")`, return market_id. Else check cache; on miss, `with self.database.session() as session: resolved = MarketRepository(session).resolve_to_db_market_id(market_id)`; store in cache; return resolved. Evict on max size (e.g. FIFO or clear when full). |
| 1.2 | Use in _handle_price_update | After `market_id, outcome_id, price = parse_price_message(data)`, set `normalized_mid = self._normalize_market_id_for_heartbeat(market_id)`. If normalized_mid is None and market_id was 0x, log DEBUG `heartbeat_skip_unresolved_market`, wire_id=market_id, stream=price; skip heartbeat (don’t call record_message). Else build `sub_id = f"price:{normalized_mid or market_id}:{outcome_id}"` and call `self.monitor.record_message("price", sub_id)`. Rest of handler (on_price_update, latency, etc.) unchanged. |
| 1.3 | Use in _handle_orderbook_update | Same pattern: after parse_orderbook_message, normalize market_id; if 0x and resolved None, skip record_message and log DEBUG; else build sub_id with normalized id and record_message. |

### Phase 2 — Tests

| # | Task | Details |
|---|------|--------|
| 2.1 | Unit test: normalization used in heartbeat path | In tests/unit (e.g. test_realtime_ingestion_heartbeat.py or extend test_pipeline_monitor.py): create RealtimeIngestionService with mock DB; mock MarketRepository.resolve_to_db_market_id to return numeric for 0x input. Call _handle_price_update with payload containing condition_id; assert monitor.heartbeat.record_message was called with sub_id containing the numeric id. |
| 2.2 | Unit test: skip when unresolved | Payload with condition_id; resolve_to_db_market_id returns None. Assert record_message not called (or only for non-heartbeat path if any); assert debug log or no new auto-registered subscription for that id. |
| 2.3 | Unit test: numeric passthrough | Payload with numeric market; assert no DB call (or resolve returns same id) and sub_id uses that numeric. |
| 2.4 | Wiring test: same id at register and record (with normalization) | Register with numeric market_id; simulate message with condition_id that resolves to that numeric; assert heartbeat stays fresh (extend TestSubscriptionIdWiring or add new test). |

### Phase 3 — Observability and docs

| # | Task | Details |
|---|------|--------|
| 3.1 | DEBUG log when skipping | `heartbeat_skip_unresolved_market`, wire_id=..., stream=price|orderbook. |
| 3.2 | Optional: log cache stats | Periodically or on health_check: cache size / hit rate if easy. Not required for MVP. |
| 3.3 | Update TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md | In Option B section: add “Implemented: RealtimeIngestionService normalizes market_id at record_message via MarketRepository.resolve_to_db_market_id; see OPTION_B_SUBSCRIPTION_ID_ALIGNMENT_PLAN.md.” |
| 3.4 | Update MARKET_IDENTITY.md | Under “Entry points that resolve”, add: “RealtimeIngestionService (_handle_price_update, _handle_orderbook_update) for subscription heartbeat subscription_id alignment.” |

### Phase 4 — Validation in production

| # | Task | Details |
|---|------|--------|
| 4.1 | Deploy with Option B | Keep POLYTRADER_REALTIME_ARBITRAGE_ENABLED=true on trading loop. |
| 4.2 | Check subscription_health_check | After 2–5 minutes, stale_percentage should drop (e.g. &lt; 50% or healthy_count &gt; 0). If still 100% stale, re-check DEBUG logs (heartbeat_auto_registered vs subscription_ids_registered) and outcome_id format. |
| 4.3 | If markets not canonicalized | If many heartbeat_skip_unresolved_market, ensure data-collection/discovery has run so markets have condition_id and canonical numeric id; or accept that those markets won’t contribute to heartbeat until canonicalized. |

---

## 4. File checklist

| File | Change |
|------|--------|
| `src/polytrader/data/ingestion/realtime_ingestion.py` | ✅ Add _market_id_resolve_cache and _normalize_market_id_for_heartbeat; in _handle_price_update and _handle_orderbook_update, normalize market_id before building sub_id and calling record_message; skip + DEBUG log when 0x and resolved None. |
| `tests/unit/test_realtime_ingestion_heartbeat.py` | ✅ Tests for normalization in heartbeat path, skip when unresolved, numeric passthrough, condition_id normalized in price and orderbook handlers. |
| `docs/audit/TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md` | Option B: note implementation and link to this plan. |
| `docs/MARKET_IDENTITY.md` | Add RealtimeIngestionService to entry points that resolve. |

---

## 5. Dependencies and risks

- **Database:** RealtimeIngestionService already has `self.database`; sync session is available. No new dependencies.
- **MarketRepository:** Already has resolve_to_db_market_id; used elsewhere. No API change.
- **Risk:** Markets not yet in DB or with condition_id not canonicalized will not update heartbeat for those subscription IDs until discovery/canonicalization runs. Acceptable; avoids wrong id format.
- **Performance:** One cache lookup per message; DB only on cache miss and when market_id is 0x. Bounded cache prevents unbounded memory.

---

## 6. Success criteria

- With realtime arbitrage enabled on the trading loop, after Option B implementation and deploy:
  - **subscription_health_check** shows healthy_count &gt; 0 and stale_percentage &lt; 100% when Polymarket sends price/orderbook updates for the subscribed markets.
- Unit tests cover: normalize 0x → numeric in heartbeat path, skip when unresolved, numeric passthrough, and wiring (register numeric + message with condition_id that resolves → heartbeat fresh).

---

## 7. Assessment: root cause, integration, compatibility, downsides

### Root cause fix? **Yes.**

- **Symptom:** 100% stale (0 healthy) for 32 subscriptions.
- **Cause:** Subscription IDs at **register** use numeric `market.id`; at **record_message** we use whatever Polymarket sent (often `condition_id`). So the IDs never match and the 32 registered subscriptions never receive `record_message`.
- **Fix:** Normalize wire `market_id` to numeric in the record_message path so the same format is used on both sides. That directly removes the cause (ID format mismatch), rather than hiding the symptom (e.g. disabling the check or raising the threshold).

### Integrates well? **Yes.**

- **Market identity contract:** [MARKET_IDENTITY.md](../MARKET_IDENTITY.md) says: “Any code path that receives a market identifier from an external source (broker API, WebSocket, …) must resolve it to the numeric DB id … Use `MarketRepository.resolve_to_db_market_id(wire_id)`.” Option B does exactly that at the WebSocket message entry point for the heartbeat path.
- **Same resolver, same pattern:** Orderbook ingestion, orderbook streaming, intelligence collector, resolution monitor, and position sync already resolve wire ids via `resolve_to_db_market_id`. Adding RealtimeIngestionService (for subscription_id only) follows the same pattern and keeps “resolve at service entry” consistent.
- **Scope:** Only the **heartbeat** path (building `sub_id` and calling `record_message`) is changed. Parsing, callbacks (`on_price_update`, `on_orderbook_update`), and any persistence are unchanged.

### Compatible with remaining infra? **Yes.**

- **DB / repo:** Uses existing `MarketRepository.resolve_to_db_market_id` and `self.database.session()`; no new APIs or schema.
- **Data collection separate:** Option B only affects the trading loop’s RealtimeIngestionService. The separate data-collection service and its pipeline monitor are untouched.
- **Session usage:** Sync session inside an async handler is already used elsewhere (e.g. orderbook ingestion, resolution monitor). No new concurrency or lifecycle pattern.

### Downsides

| Downside | Mitigation |
|----------|------------|
| **Markets not in DB or not canonicalized** | For those, resolver returns `None`; we skip `record_message` and log DEBUG. Those subscription IDs stay stale until discovery/canonicalization runs. Acceptable: we avoid wrong id format; once the market is canonicalized, later messages will resolve and heartbeats will update. |
| **DB in hot path** | Resolution is a quick lookup; cache (bounded, e.g. 1000) avoids DB on most messages after warm-up. Numeric wire ids short-circuit without DB. |
| **Cache is per-process** | If multiple RealtimeIngestionService instances exist, each has its own cache. No shared state; no problem. |
| **Blocking call in async handler** | One sync session + resolver call per cache miss. Same pattern as other ingestion paths; keep resolution fast and cache to limit misses. |

---

## 8. References

- [TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md](TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md)
- [M017_STALE_SUBSCRIPTIONS_FIX.md](M017_STALE_SUBSCRIPTIONS_FIX.md)
- [MARKET_IDENTITY.md](../MARKET_IDENTITY.md)
- `src/polytrader/core/price_message_parsing.py` — parse_price_message, parse_orderbook_message
- `src/polytrader/data/storage/repositories/market_repository.py` — resolve_to_db_market_id (and get_by_condition_id)
- `tests/unit/test_pipeline_monitor.py` — TestSubscriptionIdWiring
