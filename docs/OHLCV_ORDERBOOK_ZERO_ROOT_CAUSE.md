# Why OHLCV and Orderbook Stay at 0 (Logs + CLOB)

## Summary

**orderbook_snapshots** and **ohlcv_bars** can remain 0 for several reasons:

0. **Railway bootstrap schema**: If only `bootstrap-database.py` was run (no full migrations), the `markets` table may have lacked `volume_24h`. The collection query then fails with "column volume_24h does not exist" or returns no rows. **Fix**: Bootstrap schema has been updated to include `volume_24h`, `volume_total`, `resolved_outcome_id`, and `slug`. Re-run `bootstrap-database.py` on existing DBs so the embedded `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements add the missing columns.
1. **Orderbook**: CLOB API circuit breaker is **OPEN** when using unlimited markets. We call `get_orderbook` for ~31k outcomes every 300s → rate limit / errors → circuit opens → all calls fail fast.
2. **OHLCV**: WebSocket **keeps disconnecting** (~1 min) when subscribing to ~31k tokens → connection closes before we receive enough price updates to flush bars.

**Railway**: The Procfile and `scripts/railway/start-collection.sh` / `deployment/railway/start-collection.sh` use **capped limits** (`--ohlcv-limit 500 --orderbook-limit 500`). Do **not** use `--all` in production.

---

## 0. Bootstrap Schema Missing volume_24h (Railway)

### What happens

- On Railway, services run `deployment/railway/bootstrap-database.py` (not full migrations). The **original** bootstrap created `markets` with `volume` and `liquidity` only, and no `volume_24h`.
- `_get_active_markets()` in `start_unified_collection.py` queries `m.volume_24h` and orders by `m.volume_24h`. If the column does not exist, PostgreSQL raises an error and collection fails (or returns no rows).
- Result: **ohlcv_no_markets** / **orderbook_no_markets** or a Python traceback, and **orderbook_snapshots** / **ohlcv_bars** stay 0.

### Fix

- The bootstrap schema in `deployment/railway/bootstrap-database.py` has been updated to add `slug`, `volume_24h`, `volume_total`, `resolved_outcome_id` to `markets`, and `resolved_price`, `is_winning` to `outcomes`.
- The bootstrap script also runs `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` for these columns, so **existing** Railway DBs that already ran the old bootstrap will get the new columns on the next bootstrap run (e.g. on next deploy).
- Re-run bootstrap (or redeploy the collection service so it runs bootstrap on startup). Then verify: `SELECT column_name FROM information_schema.columns WHERE table_name = 'markets' AND column_name = 'volume_24h';` should return one row.

---

## 1. Orderbook: Circuit Breaker Stays Open

### What the logs show

```
orderbook_ingestion_failed  error="Circuit breaker 'clob_api' is OPEN. Last failure: ..."
clob_api_circuit_breaker_open  message='CLOB API circuit breaker is open, falling back to paper trading'
```

### Data flow

- `start-collection.sh` runs with `--all` → `orderbook_limit = 0` (no limit).
- `_get_active_markets(limit=0)` returns **~31,162** (market_id, outcome_id) pairs (open markets, min liquidity 500, with `clob_token_id`).
- Every **300 seconds** the orderbook collector loops over all pairs and calls `clob_client.get_orderbook(market_id, outcome_id)` for each.
- That is **~31k CLOB REST calls per cycle** (~104 calls/second if done in parallel, or a long burst).
- Polymarket CLOB is rate-limited; we see failures (429 / timeouts) → circuit breaker counts failures.
- After **10 failures** (`failure_threshold=10` in `clob_client.py`), the circuit opens.
- While open, **every** `get_orderbook` call raises `CircuitBreakerOpenError` immediately (no CLOB call).
- After **60 seconds** (`timeout_seconds=60`), the breaker goes half-open and allows one call; that call often fails again (still rate-limited) → circuit re-opens.
- So we never complete a full cycle; **orderbook_snapshots** stays 0.

### Relevant code

- **Circuit breaker config**: `src/polytrader/data/polymarket/clob_client.py`  
  `CircuitBreakerConfig(failure_threshold=10, timeout_seconds=60)`
- **Orderbook collector**: `scripts/core/start/start_unified_collection.py`  
  `_run_orderbook_collector()` → `_get_active_markets(limit=self.orderbook_limit)` then one `ingest_snapshot()` per outcome.
- **Railway start**: Use `scripts/railway/start-collection.sh` or the Procfile `collection` line; both pass `--ohlcv-limit 500 --orderbook-limit 500` (no `--all`). If you override the start command, do not use `--all`.

---

## 2. OHLCV: WebSocket Disconnects Before Bars Are Flushed

### What the logs show

```
websocket_connection_closed
websocket_reconnecting  attempt=1  delay=1.0  max_attempts=10
websocket_connected  channel=market  url=wss://ws-subscriptions-clob.polymarket.com/ws/market
websocket_reconnected
```

This pattern repeats every ~1 minute: connect → reconnect shortly after.

### Data flow

- Again `--all` → `ohlcv_limit = 0` → **~31k** (market_id, outcome_id) pairs.
- OHLCV collector uses `RealtimeIngestionService.start(market_outcomes=...)` which, for **each** pair, calls `websocket_client.subscribe_price(market_id, outcome_id, callback)`.
- Each `subscribe_price` sends one WebSocket message: `{"operation": "subscribe", "assets_ids": [outcome_id]}`.
- So we send **~31k subscription messages** on one connection. That implies:
  - Long time to send (or high message rate).
  - Possible server-side limits on subscriptions per connection or message rate.
  - Idle/timeout or connection closure from Polymarket’s side.
- Logs show the connection closing about once per minute, so we rarely stay connected long enough to:
  - Receive many price updates, and
  - Wait for the 5-minute bar interval and flush OHLCV bars.
- Result: **ohlcv_bars** stays 0.

### Relevant code

- **Realtime ingestion**: `src/polytrader/data/ingestion/realtime_ingestion.py`  
  `start(market_outcomes)` → for each `(market_id, outcome_id)` → `subscribe_price(...)`.
- **WebSocket**: `src/polytrader/data/polymarket/websocket_client.py`  
  `subscribe_price` sends one message per outcome; reconnection logic resubscribes all.
- **OHLCV collector**: `scripts/core/start/start_unified_collection.py`  
  `_run_ohlcv_collector()` → `_get_active_markets(limit=self.ohlcv_limit)` → `ingestion.start(market_outcomes=...)`.
- **Railway start**: Use capped limits (see above); do not use `--all`.

---

## 3. Root Cause in One Line

- **Orderbook at 0**: Too many CLOB `get_orderbook` calls per cycle (~31k) → rate limit / errors → circuit breaker opens and stays open → no snapshots written.
- **OHLCV at 0**: Too many WebSocket subscriptions (~31k) → connection keeps closing → not enough stable connection time to receive prices and flush 5-minute bars.

---

## 4. Recommended Fixes

1. **Cap number of markets for OHLCV and orderbook**  
   Do not use unlimited when running in production. For example, in `deployment/railway/start-collection.sh`, pass:
   - `--ohlcv-limit 500` (or 1000) so we subscribe to at most 500/1000 outcomes.
   - `--orderbook-limit 500` (or 1000) so we call `get_orderbook` at most 500/1000 times per cycle.  
   `_get_active_markets` already orders by `volume_24h DESC NULLS LAST, liquidity DESC NULLS LAST`, so the cap keeps the most liquid/traded markets.

2. **Orderbook: optional batching / backoff**  
   If 500 is still too many for CLOB rate limits, process in batches (e.g. 100 outcomes per cycle) with a short delay between batches, or increase `orderbook-interval` so we do fewer cycles per hour.

3. **OHLCV: optional batching of subscriptions**  
   If the WebSocket supports subscribing to multiple `assets_ids` in one message, send fewer, larger messages instead of 31k single-asset messages (would require checking Polymarket WebSocket API).

4. **Circuit breaker (orderbook)**  
   If we still hit rate limits with a cap, consider a longer `timeout_seconds` for the CLOB circuit breaker (e.g. 300) so we don’t retry too soon after a 429.

---

## 5. Verification After Applying Caps

- **Schema (Railway)**: `SELECT column_name FROM information_schema.columns WHERE table_name = 'markets' AND column_name = 'volume_24h';` should return one row. If not, re-run `bootstrap-database.py`.
- **Markets in DB**: Discovery must run first. `SELECT COUNT(*) FROM markets;` and `SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL;` should be > 0.
- **Orderbook**: Logs should show `orderbook_cycle_complete` with `snapshots > 0` and no constant `orderbook_ingestion_failed` / `Circuit breaker 'clob_api' is OPEN`. DB: `SELECT COUNT(*) FROM orderbook_snapshots` should increase over time.
- **OHLCV**: Logs should show fewer `websocket_connection_closed` / `websocket_reconnecting` and eventually `ohlcv_bars_saved`. DB: `SELECT COUNT(*) FROM ohlcv_bars` should increase after 5+ minutes of stable connection.
