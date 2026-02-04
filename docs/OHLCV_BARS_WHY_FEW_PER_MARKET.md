# Why Do We Have So Few OHLCV Bars Per Market?

## Your expectation (correct in principle)

For a market open 30 days with **1h resolution**, you’d expect:

- **30 × 24 = 720 bars** per outcome (one bar per hour).

We see **~39 bars per market on average** (median ~17). So we’re far below that.

## Root cause: bars come only from hours with trades

Our main OHLCV backfill is **trades-based** (`scripts/backfill_trades_to_ohlcv.py` and the shared `OHLCVBuilder` logic):

1. We fetch **trades** from the Data-API for each market.
2. We **resample** those trades into 1h (or 5m) buckets with pandas:

   ```python
   ohlcv = outcome_df.resample(freq, on="timestamp").agg({
       "price": ["first", "max", "min", "last"],
       "size": "sum",
   })
   ohlcv = ohlcv.dropna()
   ```

3. **Pandas `resample(...).agg(...)` only creates a row for periods that contain at least one row in the source data.** So we get **one 1h bar only for hours that had at least one trade**. Hours with zero trades produce **no bar** (we do not insert “empty” or forward-filled bars).

So:

- **30 days × 24 h = 720 bars** would only happen if there were **trades in every single hour**.
- In practice, many prediction markets trade in **bursts** (launch, news, near resolution), not every hour. If a market traded on only ~20 hours over 30 days, we get **~20 bars per outcome** (~40 per market with 2 outcomes) — which matches the kind of numbers we see.

So the low bar count is **not** a bug in the bar-building logic; it’s a direct consequence of:

- Using **only trade timestamps** to define bars.
- **Not** filling gaps (no “synthetic” bars for hours with no trades).

## What would give 30×24 bars per market?

To get one bar per hour for the whole lifetime you’d need one of:

1. **Continuous price source**  
   e.g. CLOB `/prices-history` (or similar) that returns a point every hour regardless of trades. Then we’d have one bar per hour by construction (if we backfill from that and our code emits one bar per API point).

2. **Gap-fill after building from trades**  
   After building bars from trades, **fill missing hours** in the market’s active window (e.g. from first to last trade or from market start to end):
   - Insert a bar for each missing hour with: **open = high = low = close = last known close**, **volume = 0** (or equivalent convention).
   - That would give **30×24 bars** for a 30-day market even when only ~20 hours had trades.

## Summary

| Question | Answer |
|----------|--------|
| Why so few bars per market? | We only create a bar for each 1h (or 5m) **period that had at least one trade**. No bar is created for hours with zero trades. |
| Is 30×24 bars possible with current data? | Only if the market had trades in every hour, which is rare. |
| How to get 30×24 bars anyway? | Use a continuous price API, and/or add a **gap-fill** step that inserts synthetic bars (e.g. forward-fill last price, volume=0) for missing hours in the market’s range. |

So: **you’re not getting the bar-count logic wrong** — a 30-day market *could* have 720 bars. We currently don’t have that many because we **only create bars from trade activity** and don’t fill empty hours.

---

## FAQ: Timestamp logic, completeness, gap-fill, real-life

### 1. Do agents understand timestamps with gaps?

**Yes.** The backtest and strategies are written for sparse bars:

- **Backtest:** Time advances by a fixed timestep (e.g. 1 minute). At each `current_time`, the data provider returns **all bars with `bar.timestamp <= current_time`**. There is no assumption that bars exist every hour; the list can have gaps.
- **State at time T:** We use “last known” data: `ohlcv_bars` is whatever bars we have up to T, and the engine builds `MarketData.ohlcv` as a DataFrame whose index is those bar timestamps (so the index is sparse).
- **Strategies:** They use bar count (`len(ohlcv)`) and “last N bars” (`ohlcv.iloc[-lookback:]`), not “bar at hour i”. So they work on **ordered bars**, not on a fixed clock grid. Gaps are fine.

So the timestamp logic is consistent: **only data up to current time, bars only where we have them.**

### 2. Are we certain we have all bars from a particular market?

We have **all bars that can be built from the trades we fetched**:

- We call `fetch_all_trades(condition_id)` and paginate with `limit=10000` until a page returns fewer than 10k trades, so we pull everything the API returns for that market.
- Bars are then built from that full trade list (resample → one bar per bucket that has ≥1 trade).

We are **not** certain that:

- The Data API returns every trade ever (they may cap history or retention).
- No page was lost to network/errors (we don’t checksum or verify “no more data”).

So: **completeness is “all bars from the trades we successfully fetched”; we are not 100% guaranteed to have every trade the exchange ever had.**

### 3. Could we backfill missing times with the price data we have?

**Yes.** For each (market, outcome, timeframe) we can:

- Take the range `[first_bar_timestamp, last_bar_timestamp]` (or market start/end).
- For every missing period (e.g. every missing 1h slot), insert a **synthetic bar**:  
  `open = high = low = close = previous bar’s close`, `volume = 0`.

That gives one bar per hour in the range (or per 5m, etc.) and uses only information we already have (no look-ahead). Implementing this as an optional post-pass after trades→OHLCV would yield “full” bar counts (e.g. 30×24 for 30 days) for backtesting.

### 4. Would real-life collection have similar limitations?

**Yes, if we build bars the same way in production:**

- If we only create/update a bar when a trade arrives in that bucket, we get the same sparsity: bars only when there is trade activity.
- So live collection would also give “few bars per market” unless we change the design.

To get **continuous** bars in real-time we’d need one of:

- A feed or job that, **every interval** (e.g. every 1h), writes a bar: e.g. “last known price” as open/high/low/close, volume=0 for that period (even when no trade occurred).
- Or a data source that already provides a point per interval (e.g. CLOB “price at end of hour”).

So: **same limitation in real-life unless we add scheduled “snapshot” bars or use a continuous price source.**
