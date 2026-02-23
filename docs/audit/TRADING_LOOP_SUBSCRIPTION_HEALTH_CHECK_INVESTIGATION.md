# Trading loop: subscription_health_check 100% stale — investigation

**Context:** `subscription_health_check` with 32 total, 32 stale, 0 healthy is logged by the **trading loop** (paper-trading) service. Data collection is a **separate** service. This doc explains where those 32 subscriptions come from and how to fix or silence the warning.

---

## 1. Source of the 32 subscriptions

The trading loop runs a **realtime arbitrage** path that starts its own **RealtimeIngestionService** and WebSocket subscriptions:

- **TradingOrchestrator** (`orchestration/trading_loop.py`): when `realtime_arbitrage_enabled` is True (default), it creates **ArbitrageHandler** and **RealtimeArbitrageDetector**.
- In **`run()`**, it calls `await self.arbitrage_handler.start_realtime_arbitrage_ingestion()`.
- **ArbitrageHandler.start_realtime_arbitrage_ingestion()** (`orchestration/hot_paths/arbitrage_handler.py`):
  - Finds up to 30 “statistical arbitrage” markets via `MarketFilter.find_statistical_arbitrage_markets(..., limit=30)`.
  - For each market, loads outcomes with `clob_token_id` and builds `market_outcomes = [(market.id, outcome.clob_token_id), ...]`.
  - Starts **RealtimeIngestionService** with that list and subscribes to **price** and **orderbook** for each (market_id, outcome_id) pair.
- **RealtimeIngestionService** uses **PipelineMonitor** (HeartbeatMonitor): it **registers** subscription IDs like `price:{market_id}:{outcome_id}` and `orderbook:{market_id}:{outcome_id}`. So ~16 market–outcome pairs → 32 subscriptions (price + orderbook each).

So the **32 subscriptions** are the trading loop’s **arbitrage WebSocket subscriptions**, not the data-collection service’s. They are tracked by `polytrader.data.ingestion.pipeline_monitor` inside the same process.

---

## 2. Why they are 100% stale

A subscription is “stale” when no message has been recorded for it within `pipeline_stale_threshold_seconds` (default 60s). So **0 healthy** means **no WebSocket message has been recorded for any of those 32 subscription IDs** since the last health check.

Possible causes:

1. **Subscription ID mismatch (most likely)**  
   - **Register:** Arbitrage handler passes `(market.id, outcome.clob_token_id)` with **numeric** `market.id` from DB. So we register e.g. `price:1349991:12345` and `orderbook:1349991:12345`.  
   - **Record:** When a message arrives, `parse_price_message(data)` / `parse_orderbook_message(data)` take `market_id` from `data.get("market")` or `data.get("condition_id")`. Polymarket often sends **condition_id (hex)**, so we build e.g. `price:0xabc...:12345`.  
   - If **market_id** at register (numeric) ≠ **market_id** in payload (condition_id), the subscription IDs never match → `record_message` never updates the 32 registered IDs → they stay stale. (Incoming messages may auto-register *new* IDs, so you might see `heartbeat_auto_registered` in DEBUG.)

2. **WebSocket not connected or not receiving**  
   - Second WebSocket from the same app (data collection is separate but trading loop opens another) might be rate-limited or disconnected.  
   - Or the trading loop’s WebSocket never connects successfully, so no messages at all.

3. **Low update frequency**  
   - Less likely for 100% stale: Polymarket would have to send no updates for any of the 32 in 60s.

---

## 3. Recommendation when data collection is separate

Because **data collection is a separate service**, the trading loop does not need a second, duplicate WebSocket for price/orderbook just for arbitrage. That duplicate connection is what produces the 32 subscriptions and the 100% stale warning.

**Option A — Disable realtime arbitrage on the trading loop (recommended)**

- Set **`POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false`** (or `realtime_arbitrage_enabled=false` in config) for the **paper-trading / trading loop** service.
- Effect: trading loop no longer starts `RealtimeIngestionService` or the pipeline monitor for arbitrage → no `subscription_health_check` from the trading loop, no duplicate WebSocket.
- Arbitrage can still be driven later by a shared data pipeline or by re-enabling when subscription IDs are fixed.

**Option B — Fix subscription ID alignment (if you keep realtime arbitrage on the loop)** ✅ Implemented

- Ensure the same **market_id** (and outcome_id) format is used at **register** and in **record_message** by normalizing wire `condition_id` → numeric in the heartbeat path. Full investigation and implementation plan: **[OPTION_B_SUBSCRIPTION_ID_ALIGNMENT_PLAN.md](OPTION_B_SUBSCRIPTION_ID_ALIGNMENT_PLAN.md)**.
- **Implemented:** RealtimeIngestionService normalizes `market_id` in `_handle_price_update` and `_handle_orderbook_update` via `MarketRepository.resolve_to_db_market_id` (with a bounded in-memory cache) before building `sub_id` and calling `record_message`; when wire id is 0x and resolver returns None, heartbeat is skipped and DEBUG logged. Unit tests: `tests/unit/test_realtime_ingestion_heartbeat.py`.
- See also M017 and `price_message_parsing.py` / `realtime_ingestion.py`.

---

## 4. Config change (env override)

- **Config:** `realtime_arbitrage_enabled` in `core/config.py` now has  
  `validation_alias=AliasChoices("polytrader_realtime_arbitrage_enabled", "realtime_arbitrage_enabled")`.
- **Env (Railway):** Set `POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false` on the **paper-trading** (trading loop) service to disable the duplicate arbitrage WebSocket and remove the 32-subscription, 100% stale `subscription_health_check` from that service.

---

## 5. References

- **Runbook:** [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) — Data collection logs runbook (`subscription_health_check`).
- **M017:** [M017_STALE_SUBSCRIPTIONS_FIX.md](M017_STALE_SUBSCRIPTIONS_FIX.md) — ID wiring, `heartbeat_auto_registered`, `parse_orderbook_message`.
- **WebSocket comment:** `data/polymarket/websocket_client.py` — “Polymarket may send market as condition_id (0x...) while we register with numeric market_id”.
- **Arbitrage start:** `orchestration/trading_loop.py` (run), `orchestration/hot_paths/arbitrage_handler.py` (`start_realtime_arbitrage_ingestion`).
