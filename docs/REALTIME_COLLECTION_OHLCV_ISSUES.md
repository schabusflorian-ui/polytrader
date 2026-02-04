# Real-Time Collection: Do the Same OHLCV Issues Apply?

**Short answer: Yes.** Real-time collection has the same type of limitation: we only write a bar when there was **activity** (price updates) in the interval. We do **not** write a bar for intervals with no activity.

---

## Where Real-Time Collection Lives

1. **`scripts/core/start/start_realtime_collection.py`** – `RealtimeCollector`  
   Uses `RealtimeIngestionService`, WebSocket price updates, and a **periodic** OHLCV creation task.

2. **`scripts/core/start/start_unified_collection.py`** – `_run_ohlcv_collector()`  
   Same pattern: `RealtimeIngestionService`, price buffer, save bars every `ohlcv_interval` minutes.

3. **`RealtimeIngestionService`** (in `src/polytrader/data/ingestion/realtime_ingestion.py`)  
   Subscribes to WebSocket and calls `on_price_update` / `on_orderbook_update` when events arrive.

---

## How Real-Time OHLCV Bars Are Created

1. **Incoming data:** WebSocket delivers **price updates** (e.g. `price_change`, `last_trade_price`). Each update is pushed into a **per-outcome buffer**: `price_buffer[outcome_id].append((timestamp, price))`.

2. **Timer:** A task runs every 10 seconds and checks whether `now - last_ohlcv_save >= ohlcv_interval` (e.g. 5 minutes). When the interval has passed, it calls `_create_ohlcv_bars()` and sets `last_ohlcv_save = now`.

3. **Bar creation:** For each outcome, we take **all ticks in the buffer** for that outcome, compute OHLCV (open=first, high=max, low=min, close=last, volume=tick count), set bar timestamp to **first tick timestamp**, persist the bar, then **clear that outcome’s buffer**.

4. **If there were no ticks in the interval:** The buffer for that outcome is empty. We **skip** that outcome (no bar is written). We do **not** emit a “snapshot” bar with last-known price and volume=0.

So:

- **Bar only when there was ≥1 price update in the interval** – same idea as backfill “bar only when there was ≥1 trade in the hour”.
- **No bar for quiet intervals** – illiquid or inactive markets get gaps in real-time too.
- **Bar timestamp = first tick in the window**, not the interval start (e.g. 10:00:00). So bars are not aligned to a fixed clock grid; alignment with backtest 1h bars may be loose.

---

## Do the Same Issues Apply?

| Issue | Backfill (trades) | Real-time (WebSocket) |
|-------|-------------------|------------------------|
| **Bar only when activity?** | Yes: one bar per 1h bucket that had ≥1 trade. | Yes: one bar per N‑minute window that had ≥1 price update. |
| **Gaps when no activity?** | Yes: no bar for hours with no trades. | Yes: no bar for intervals with no price updates. |
| **Could we fill gaps?** | Yes: insert synthetic bars (e.g. last close, volume=0) for missing periods. | Yes: every interval, write a “snapshot” bar (last known price, volume=0) when the buffer is empty. |
| **Real-life same limitation?** | N/A (historical). | Yes: current real-time logic has the same limitation. |

So **yes** – the same issues apply to real-time collection: sparse bars where we only have activity, and no continuous timeline unless we add gap-filling.

---

## Recommendations

1. **Optional gap-fill in real-time**  
   When the timer fires and the buffer for an outcome is **empty**, optionally write a **snapshot bar**:  
   `open = high = low = close = last_known_price` (e.g. from last bar or last tick), `volume = 0`, `timestamp = interval_start` (e.g. top of the 5‑minute or 1h window).  
   That would give one bar per interval for every subscribed market/outcome, matching the “continuous bars” behaviour discussed for backfill.

2. **Align bar timestamp to interval start**  
   Use the **interval start** (e.g. 10:00:00, 10:05:00) as the bar’s `timestamp` instead of the first tick. That keeps real-time bars aligned with backtest expectations (e.g. 1h bars on the hour).

3. **Use `create_or_update` / upsert**  
   Ensure real-time bar writes use the same upsert pattern as backfill (e.g. `create_or_update` or `bulk_create_or_update`) so we don’t create duplicates if the same interval is written more than once.

---

## Summary

- Real-time collection **does** have the same kind of limitation: bars only when there are price updates in the interval; no bar for quiet intervals.
- To get continuous bars in real-time, we’d need to add **scheduled snapshot bars** (last known price, volume=0) when the buffer is empty, and ideally align bar timestamps to interval start and use upserts.
