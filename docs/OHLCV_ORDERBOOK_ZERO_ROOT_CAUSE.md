# Why OHLCV and Orderbook Stay at 0 (Logs + CLOB)

## Summary

**orderbook_snapshots** and **ohlcv_bars** can remain 0 for several reasons:

0. **Railway bootstrap schema**: If only `bootstrap-database.py` was run (no full migrations), the `markets` table may have lacked `volume_24h`. The collection query then fails with "column volume_24h does not exist" or returns no rows. **Fix**: Bootstrap schema has been updated to include `volume_24h`, `volume_total`, `resolved_outcome_id`, and `slug`. Re-run `bootstrap-database.py` on existing DBs so the embedded `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements add the missing columns.
1. **Orderbook**: CLOB API circuit breaker is **OPEN** when using unlimited markets. We call `get_orderbook` for ~31k outcomes every 300s → rate limit / errors → circuit opens → all calls fail fast.
2. **OHLCV**: WebSocket **keeps disconnecting** (~1 min) when subscribing to ~31k tokens → connection closes before we receive enough price updates to flush bars.

**Railway**: The Procfile and `scripts/railway/start-collection.sh` / `deployment/railway/start-collection.sh` use **capped limits** (`--ohlcv-limit 500 --orderbook-limit 500`). Do **not** use `--all` in production.

---

## 0a. Strict liquidity filter returns 0 (Railway fresh deploy)

`_get_active_markets()` requires `COALESCE(m.liquidity, 0) >= 500 OR COALESCE(m.volume_24h, 0) > 0`. If market discovery has not yet populated `liquidity`/`volume_24h` (e.g. Gamma list endpoint omits them or discovery runs after OHLCV/orderbook), the active list is 0 and OHLCV/orderbook stay at 0.

**Fix**: `start_unified_collection.py` now uses a **fallback query** when the strict filter returns 0: it selects open markets with `clob_token_id IS NOT NULL` only (no liquidity/volume requirement), so collection can start. Once discovery updates liquidity/volume, the strict query will return rows. Log message: `active_markets_fallback_used`.

**Diagnose**: Run `railway run python scripts/diagnostics/validate_ohlcv_collection.py --diagnose` to see raw counts (markets, open, with clob_token_id, with liquidity >= 500, with volume_24h > 0).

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

## 3. OHLCV: Wrong ID for Subscriptions and Save Lookup

Even with capped limits, **ohlcv_bars** can stay 0 if:

- **Subscription**: Polymarket WebSocket expects `assets_ids` to be **CLOB token IDs**. The collector was passing our **DB outcome id** (from `outcomes.id`) to `subscribe_price`, so subscriptions did not match any asset on Polymarket’s side and no price updates were received.
- **Save**: Price updates from the WebSocket use `asset_id` / `token_id` = **CLOB token ID**. The code buffered by that id but then called `outcome_repo.get(outcome_id)`, which looks up by **DB primary key**. Lookup failed, so no bars were written.

**Fix**: `_get_active_markets` now returns `(market_id, outcome_id, clob_token_id)`. The OHLCV collector passes `(market_id, clob_token_id)` to `RealtimeIngestionService.start()` so subscriptions use CLOB token IDs. In `save_bars`, outcome is resolved with `outcome_repo.get(outcome_id) or outcome_repo.get_by_clob_token_id(outcome_id)` and the bar stores `outcome_id=outcome.id` (DB id).

---

## 4. Root Cause in One Line

- **Orderbook at 0**: Too many CLOB `get_orderbook` calls per cycle (~31k) → rate limit / errors → circuit breaker opens and stays open → no snapshots written.
- **OHLCV at 0**: (1) Too many WebSocket subscriptions (~31k) → connection keeps closing; (2) **ID mismatch**: subscribe with DB outcome id instead of CLOB token ID → no price updates; save_bars lookup by DB id while buffer is keyed by CLOB token ID → no bars written.

---

## 4a. Token IDs and orderbook snapshot FK

- **Polymarket CLOB token IDs** are long decimal strings (often 200+ digits). Do **not** filter them by length in the collector (e.g. do not skip `tid` when `len(tid) > 50`); that would skip every valid token and result in 0 orderbook snapshots.
- **Orderbook snapshots**: The table `orderbook_snapshots` has `outcome_id VARCHAR(255) REFERENCES outcomes(id)`. The CLOB API uses **CLOB token IDs**; the DB FK expects **outcomes.id** (DB primary key). `OrderbookIngestionService.ingest_snapshot` resolves CLOB token ID to DB outcome via `OutcomeRepository.get_by_clob_token_id`, then sets `snapshot.outcome_id = db_outcome.id` before `repo.create(snapshot)` so inserts satisfy the FK.

---

## 4b. 404 and circuit breaker

- Some tokens return **404** from CLOB `/book` (no orderbook for that token). Previously every 404 raised `ExecutionError`, which is in the circuit breaker’s `expected_exception` list, so 404s counted toward opening the circuit. After ~10 failures (including 404s) the breaker opened and all orderbook calls failed.
- **Fix**: CLOB `_get_orderbook_impl` now raises **`DataNotFoundError`** for 404 (not `ExecutionError`). `DataNotFoundError` is **not** in the circuit breaker’s expected exceptions, so 404 does **not** increment the failure count. Orderbook ingestion catches `DataNotFoundError`, logs at debug, and returns `False` (skip that token). This reduces circuit opens and allows successful snapshots for tokens that do have books.
- **`error=0` in logs**: Some `orderbook_ingestion_failed` entries show `error=0`. That can be the HTTP status code (e.g. truncated message) or an exception that stringifies to `"0"`. If it persists after 404 handling, check CLOB response handling and DB/repo errors (e.g. constraint or type) and log the full exception type and message.

---

## 5. Recommended Fixes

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

## 6. Log Flood and SQL Echo (Railway)

If you see **"Railway rate limit of 500 logs/sec reached"** and hundreds of `SELECT ... FROM outcomes WHERE outcomes.id = %(id_1)s` lines:

- **Cause**: `save_bars` was doing one outcome lookup per buffered key (N queries per save), and SQLAlchemy `echo=True` logs every query. With 500+ outcomes that produces 500+ log lines per save cycle.
- **Fix (code)**: OHLCV `save_bars` now **batch-resolves** outcome keys: one query loads all outcomes where `id IN (keys) OR clob_token_id IN (keys)`, then we resolve in memory. This cuts N queries to 1 and greatly reduces log volume.
- **Fix (env)**: On Railway, set `ENVIRONMENT=production` so the app uses `echo=False` for the database engine (see `polytrader.core.config` and `polytrader.data.storage.database`).

---

## 7. Downsides of the Fixes

- **Batch outcome resolution**: We load all outcomes matching buffer keys in one query. If the buffer has 500 keys and many are unknown (e.g. WebSocket sends IDs we don’t have in `outcomes`), we still only load rows that exist; the `IN (keys)` list is at most 500, which is fine for PostgreSQL. **Stale snapshot**: Outcomes are resolved once at the start of `save_bars`; if an outcome row changed in the same second (e.g. market_id), we use the snapshot. That’s acceptable for OHLCV bar creation.
- **3-tuple from _get_active_markets**: Any new caller must unpack `(market_id, outcome_id, clob_token_id)`. Existing OHLCV and orderbook paths are updated; no other callers found.
- **Bar timestamp**: We use `timestamps[0]` (first tick in the buffer) as the bar’s `timestamp`. We do **not** align to the 5‑minute bucket (e.g. floor to 07:35:00). So the same logical 5‑minute window could get two rows with slightly different timestamps (e.g. 07:35:00.123 and 07:35:00.456) if `save_bars` runs twice (e.g. after restart). The unique constraint is `(market_id, outcome_id, timestamp, timeframe)`, so both would be stored. **Improvement**: Align bar `timestamp` to the interval (e.g. `timestamps[0].replace(second=0, microsecond=0)` and then floor to 5‑min) so one bar per bucket and no logical duplicates.

---

## 8. Other Issues to Investigate

1. **Why bars were still 0 despite many outcome lookups**  
   Logs showed `get(outcome_id)` with ids like `1318162-0`. If the DB uses the same format (Gamma: `id = f"{market_id}-{i}"`), lookups should succeed. If bars stay 0 after deploy: (a) Confirm outcome ids on Railway: `SELECT id, market_id, clob_token_id FROM outcomes LIMIT 5;` (b) Check for insert/commit failures: look for `ohlcv_save_error` in logs or unique/constraint errors. (c) Ensure `ENVIRONMENT=production` so SQL echo is off and logs are readable.

2. **WebSocket disconnects**  
   If `websocket_connection_closed` / `websocket_reconnecting` still appear often with 500 subscriptions, the server may be closing idle or overloaded connections. Lower `--ohlcv-limit` (e.g. 100–200) to reduce subscription count; the WebSocket client uses `ping_interval=30`, `ping_timeout=10` for keepalive and exponential backoff on reconnect.

3. **Orderbook still 0**  
   We now pass `clob_token_id` to `ingest_snapshot`. If `orderbook_snapshots` stays 0, check: CLOB circuit breaker open in logs, rate limits (429), and `orderbook_cycle_complete` with `snapshots > 0`. If the breaker keeps opening, lower `--orderbook-limit` (e.g. 100–200) or increase `orderbook-interval`. CLOB client (`clob_client.py`) uses `failure_threshold=10`, `timeout_seconds=60`; get_orderbook is rate-limited (15 req/s) and the collector adds a short delay between calls to stay under CLOB limits.

4. **Config: ENVIRONMENT and echo**  
   Confirm `polytrader.core.config` reads `ENVIRONMENT` (or equivalent) and that `is_development()` is false in production so `polytrader.data.storage.database` uses `echo=False`.

---

## 8b. Why volume_24h Is 0 on Railway

**Observed**: `open markets with volume_24h > 0: 0` on Railway, while `liquidity` is populated (e.g. 15k+ markets with liquidity >= 500).

**Reasons**:

1. **Gamma API**  
   `volume_24h` is set from Gamma when we parse market data: `data.get("volume24h", 0) or data.get("volume_24h", 0)` (see `gamma_client.py`). The Gamma **events/list** (or whatever endpoint discovery uses) may not include `volume24h`, or returns 0 for many markets. So at insert time we persist 0.

2. **Incremental discovery**  
   Discovery runs with `incremental=True` by default. It **skips markets that already exist** and only inserts new ones. So even if Gamma started returning `volume24h` later, **existing** market rows are never updated with fresh Gamma data. Once a market is in the DB with `volume_24h = 0`, it stays 0 unless something else updates it (e.g. a dedicated “refresh market metrics” job that re-fetches Gamma and updates rows).

**Impact**: Collection still works because `_get_active_markets` uses `liquidity >= 500 OR volume_24h > 0`. Railway has liquidity populated, so the active list is non-empty. Ordering by `volume_24h DESC NULLS LAST, liquidity DESC NULLS LAST` still puts liquid markets first when volume_24h is 0.

**Optional improvements**: (a) Run discovery occasionally with `incremental=False` and **update** existing markets (not just insert) with Gamma’s `volume24h` / `liquidity`. (b) Or add a small job that re-fetches Gamma for open markets and updates `volume_24h` / `liquidity` so ordering and filters use fresh data.

---

## 8c. How to Validate Collection and WebSocket Issues

Use this checklist to see whether the problem is **DB/active markets**, **collection service**, **orderbook (CLOB)**, or **OHLCV (WebSocket)**.

### 1. DB and active markets (no collection service needed)

Run the diagnostic against your DB (use **public** `DATABASE_URL` if running from your machine):

```bash
DATABASE_URL='postgresql://...' python3 scripts/diagnostics/validate_ohlcv_collection.py --diagnose
```

- **total markets / open / outcomes with clob_token_id**: Should be > 0. If 0, run market discovery first.
- **open markets with liquidity >= 500**: If > 0, `_get_active_markets` will return rows (strict filter passes). If 0, the fallback (open + clob_token_id only) still returns rows if discovery has run.
- **open markets with volume_24h > 0**: Explains why ordering uses liquidity when volume_24h is 0 (see 8b).

Then run Phase 1 (subscription list + batch resolution):

```bash
DATABASE_URL='postgresql://...' python3 scripts/diagnostics/validate_ohlcv_collection.py --limit 20
```

- If this **fails**: DB or query issue (e.g. missing columns, no markets). Fix schema/discovery first.
- If this **passes**: Active list and outcome resolution work; problem is likely in collection service, CLOB, or WebSocket.

### 2. Collection service logs (Railway / your host)

In the **data-collection** (unified collection) service logs, check:

| Log message | Meaning |
|------------|--------|
| `ohlcv_no_markets` / `orderbook_no_markets` | `_get_active_markets` returned 0. Run `--diagnose` and fix DB/discovery. |
| `active_markets_fallback_used` | Strict liquidity filter returned 0; fallback (open + clob) was used. |
| `ohlcv_collector_starting` `markets=N` | N market-outcome pairs selected; N should be > 0. |
| `orderbook_cycle_complete` `snapshots=M` | M orderbook snapshots written this cycle. If M is always 0, see CLOB below. |
| `collector_failed` / `orderbook_ingestion_failed` | Error or circuit breaker; see message and CLOB/WebSocket. |
| `websocket_connection_closed` / `websocket_reconnecting` | WebSocket disconnected; see WebSocket section below. |
| `Circuit breaker 'clob_api' is OPEN` | CLOB rate limit; orderbook calls fail fast until breaker resets. |

### 3. Orderbook (CLOB) validation

- **Logs**: Search for `orderbook_ingestion_failed`, `Circuit breaker`, `429`, `clob_api`. If the circuit breaker is open, reduce `--orderbook-limit` or increase breaker `timeout_seconds`.
- **DB**: `SELECT COUNT(*) FROM orderbook_snapshots;` — should increase over time if collection is healthy. If it stays 0, CLOB is likely failing (rate limit or breaker).
- **Quick test**: Run collection with a small limit (e.g. `--orderbook-limit 10`) and check logs for `orderbook_cycle_complete` with `snapshots > 0`.

### 4. OHLCV (WebSocket) validation

- **Logs**: Search for `websocket_connected`, `websocket_connection_closed`, `websocket_reconnecting`, `ohlcv_bars_saved`. Frequent reconnect → connection or subscription load issue.
- **DB**: `SELECT COUNT(*) FROM ohlcv_bars;` — should increase after 5+ minutes of stable WebSocket and bar flush. If 0, either no price updates received or save path failing.
- **Live test from your machine** (uses your network; DB can be Railway public URL):  
  Ensures subscription list and WebSocket connectivity work; uses same DB for active markets.

  ```bash
  DATABASE_URL='postgresql://...' python3 scripts/diagnostics/validate_ohlcv_collection.py --limit 10 --live 90
  ```

  - If **Phase 1 fails**: Fix DB/active markets first.
  - If **Phase 2 reports 0 price updates**: WebSocket not receiving data (subscription format, Polymarket WS endpoint, or network). If **> 0 updates**: WebSocket path works from your host; if Railway still has 0 bars, compare Railway logs and DB (e.g. collection service may be crashing before save, or using different DB).

### 5. One-line summary

- **volume_24h = 0**: Gamma/discovery not populating it; incremental discovery doesn’t update existing rows (see 8b). Use `--diagnose` and collection logs to confirm.
- **Collection/WebSocket**: Run `--diagnose` and `--limit N`; then check collection service logs (active list size, orderbook cycle, WebSocket reconnect); run `--live 90` to validate WebSocket from your machine.

---

## 9. Validating OHLCV Collection on Railway

To verify OHLCV collection end-to-end without running the full unified collector:

1. **Phase 1 (DB and subscription, no WebSocket)**  
   Run the validation script against the Railway DB (e.g. `railway run` or set `DATABASE_URL`):
   ```bash
   railway run python scripts/diagnostics/validate_ohlcv_collection.py
   ```
   This checks: `_get_active_markets` returns markets/outcomes, subscription list is non-empty, and batch outcome resolution (same logic as `save_bars`) resolves sample keys to `OutcomeModel`. Exit 0 if Phase 1 passes.

2. **Phase 2 (short live WebSocket)**  
   To confirm price updates reach the pipeline:
   ```bash
   railway run python scripts/diagnostics/validate_ohlcv_collection.py --live 90
   ```
   Runs `RealtimeIngestionService` with the same subscription list for 90 seconds and counts price updates. If count is 0, check subscription format (CLOB token IDs) and Polymarket WebSocket connectivity.

3. **Options**  
   `--limit N` (default 5) limits how many market outcomes are used in Phase 1 and Phase 2.

---

## 10. Verification After Applying Caps

- **Schema (Railway)**: `SELECT column_name FROM information_schema.columns WHERE table_name = 'markets' AND column_name = 'volume_24h';` should return one row. If not, re-run `bootstrap-database.py`.
- **Markets in DB**: Discovery must run first. `SELECT COUNT(*) FROM markets;` and `SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL;` should be > 0.
- **Orderbook**: Logs should show `orderbook_cycle_complete` with `snapshots > 0` and no constant `orderbook_ingestion_failed` / `Circuit breaker 'clob_api' is OPEN`. DB: `SELECT COUNT(*) FROM orderbook_snapshots` should increase over time.
- **OHLCV**: Logs should show fewer `websocket_connection_closed` / `websocket_reconnecting` and eventually `ohlcv_bars_saved`. DB: `SELECT COUNT(*) FROM ohlcv_bars` should increase after 5+ minutes of stable connection.
