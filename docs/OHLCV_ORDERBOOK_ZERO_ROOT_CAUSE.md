# Why OHLCV and Orderbook Stay at 0 (Logs + CLOB)

## Summary

Both collectors run successfully (health shows ✓) but **orderbook_snapshots** and **ohlcv_bars** remain 0 because:

1. **Orderbook**: CLOB API circuit breaker is **OPEN**. We call `get_orderbook` for ~31k outcomes every 300s → rate limit / errors → circuit opens → all calls fail fast.
2. **OHLCV**: WebSocket **keeps disconnecting** (~1 min). We subscribe to ~31k tokens (one message per token) → connection closes before we receive enough price updates to flush bars.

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
- **Railway start**: `deployment/railway/start-collection.sh`  
  `--all` → no cap on number of markets.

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
- **Railway start**: same `--all` → no cap.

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

- **Orderbook**: Logs should show `orderbook_cycle_complete` with `snapshots > 0` and no constant `orderbook_ingestion_failed` / `Circuit breaker 'clob_api' is OPEN`. DB: `SELECT COUNT(*) FROM orderbook_snapshots` should increase over time.
- **OHLCV**: Logs should show fewer `websocket_connection_closed` / `websocket_reconnecting` and eventually `ohlcv_bars_saved`. DB: `SELECT COUNT(*) FROM ohlcv_bars` should increase after 5+ minutes of stable connection.
