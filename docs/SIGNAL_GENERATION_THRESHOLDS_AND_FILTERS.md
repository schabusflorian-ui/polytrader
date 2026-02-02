# Deep Dive: Thresholds and Filters That Prevent Signal Generation

This doc explains **why paper trading (and the pipeline) often produces zero signals** despite strategies running without exceptions. It covers data requirements, config thresholds, and strategy-specific filters.

---

## 1. Data availability (paper trading deploy script)

### 1.1 `market_data.all_outcomes`

- **Required by:** Almost every strategy (early exit if missing).
- **Set in deploy script:** Yes — we build `outcome_objects` from `mock_market.outcomes` and set `market_data.all_outcomes`.
- **Blocker:** Only if Gamma API returns markets without `outcomes` / `clobTokenIds` / `outcomePrices` (we see 97/100 with outcomes).

### 1.2 `market_data.ohlcv` (DataFrame)

- **Required by:** Value strategies (mean_reversion_value, momentum_value, time_decay_value), sentiment (sentiment_mean_reversion, contrarian, volatility_sentiment), technical_pattern, regime_adaptive_systematic, systematic_risk_parity, thorp_quantitative, clear_win_detection (fallback), tail_risk, statistical_arbitrage (optional for regime), and others.
- **Set in deploy script:** Only when **OHLCV bars exist in the DB** for that market (from backfill). For most markets we never backfill, so `market_data.ohlcv` is `None`.
- **Blocker:** **Most strategies that need OHLCV return empty** because we don’t have bars for most Gamma markets. Fix: backfill OHLCV for the markets you trade, or relax strategies to work without OHLCV where possible.

### 1.3 `market_data.ohlcv_bars` (list of bar-like objects)

- **Required by:** **time_decay_strategy**, **temporal_pattern_strategy**, **optimal_timing_strategy** (Agent 05 timing strategies). They check `if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 5` (or `< 10`) and use `market_data.ohlcv_bars[-1].close`, etc.
- **Set in deploy script:** **No.** We set `market_data.ohlcv` (DataFrame) but never `market_data.ohlcv_bars` (list). So these three strategies **always** return empty in paper trading.
- **Blocker:** **Critical.** Fix: when we have OHLCV rows, also build a list of bar-like objects (with `.timestamp`, `.close`, etc.) and set `market_data.ohlcv_bars`.

### 1.4 `market_data.latest_price`

- **Required by:** **sentiment_mean_reversion_enhanced**, **contrarian_strategy_enhanced** (e.g. `current_price = float(market_data.latest_price)`).
- **Set in deploy script:** **No.** So they either fail (AttributeError) or never get a valid price.
- **Blocker:** Fix: set `market_data.latest_price` from the first outcome’s price or from the last OHLCV close when available.

### 1.5 `market_data.factors` / `market_data.whale_activity`

- **Required by:** Whale/sentiment strategies (e.g. whale_following_enhanced uses `market_data.factors.smart_money_factor`).
- **Set in deploy script:** `whale_activity` is set when whale_manager and consensus exist; `market_data.factors` is set from `factor_scores` when we have whale data. When absent, strategies that require them skip or return empty (by design).

---

## 2. Config thresholds (`config/strategy_thresholds.yaml`)

- **global:** `min_edge_threshold: 0.005`, `min_confidence: 0.1`, `min_liquidity: 10`, `min_signal_strength: 0.1` (very permissive).
- **market_filter:** `min_liquidity: 1000`, `min_volume_24h: 100`, `max_time_to_close_hours: 720`, `min_time_to_close_hours: 0.5`.
- **Strategy overrides:** Many strategies use **strategy-specific** values; if not in YAML they fall back to **code defaults**, which are often stricter (e.g. statistical_arbitrage uses `min_liquidity=10000` in code).

Strategies that **don’t** read from `get_threshold_config()` use their constructor defaults only.

---

## 3. Strategy-specific filters (what actually blocks signals)

### 3.1 Liquidity

- **statistical_arbitrage:** `min_liquidity=10000` (code default). If `market.liquidity < 10000` → no signal. Gamma often returns low or zero liquidity for event-level data.
- **orderflow_strategy:** `min_liquidity: 1000` in YAML.
- **mean_reversion_value_strategy:** `min_liquidity: 1000`.
- **time_decay_strategy:** `min_liquidity: 500`.
- **whale_following_strategy:** `min_liquidity: 1000`.
- **sentiment_mean_reversion_strategy:** `min_liquidity: 1000`.
- **value_based_market_selection / clear_win_detection:** Use global or strategy min_liquidity; many also need OHLCV.

If the **event/market** object from Gamma doesn’t have a liquidity field (or it’s 0), every strategy that filters on `market.liquidity` will skip.

### 3.2 Time to close

- **statistical_arbitrage:** Requires `1 < hours_to_close < max_time_to_close_hours` (default 168). Markets closing in &lt; 1 hour or &gt; 7 days are skipped.
- **time_decay_strategy:** Uses `min_time_to_close_hours`, `max_time_to_close_hours`, `early_entry_days`, `exit_before_hours` (and needs **ohlcv_bars** first).

### 3.3 OHLCV / lookback

- **sentiment_mean_reversion_enhanced:** `len(market_data.ohlcv) >= lookback_period + 10` and `market_data.latest_price`.
- **contrarian_strategy_enhanced:** Uses `market_data.ohlcv` and `market_data.latest_price`; regime/RSI/volume checks need enough bars.
- **mean_reversion_value_strategy / momentum_value_strategy / time_decay_value_strategy:** Require `len(market_data.ohlcv) >= lookback_period` and often “close” column; otherwise return empty.
- **time_decay_strategy / temporal_pattern_strategy / optimal_timing_strategy:** Require **ohlcv_bars** (list) with at least 5 or 10 bars — **never set in deploy script**, so they always return empty.

### 3.4 Arbitrage / probability sum

- **statistical_arbitrage:** Signal only when sum of outcome prices is **&lt; 0.99** (underpriced) or **&gt; 1.01** (overpriced) (or similar threshold from `min_deviation`). Most markets have sum ≈ 1.0, so no signal.
- **sum_of_prob_arbitrage:** Requires exactly 2 outcomes; similar sum-based logic.

### 3.5 Whale / factor scores

- **whale_following_enhanced:** Needs `market_data.factors` (smart_money_factor, whale_activity_factor). Set only when we have whale consensus; otherwise no signal.
- **information_asymmetry / predictive_orderflow / information_flow:** Rely on `context.factor_scores` (and often whale data); when absent or low they filter out.

### 3.6 Regime / quality

- **sentiment_mean_reversion_enhanced:** Range-bound regime filter; if `_is_range_bound(market_data.ohlcv)` is False → no signal (and needs OHLCV).
- **contrarian_strategy_enhanced:** Trending regime, RSI, volume confirmation; needs OHLCV and `latest_price`.
- **agent_05_enhanced:** Quality filter and sub-strategies (time_decay, temporal, optimal_timing) all need **ohlcv_bars**; without them the meta-strategy gets no sub-signals.

---

## 4. Summary: why you see 0 signals

| Cause | Effect |
|-------|--------|
| **ohlcv_bars never set** | time_decay, temporal_pattern, optimal_timing (and thus agent_05_enhanced) always return empty. |
| **ohlcv usually None** | Value, sentiment, technical, and systematic strategies that need OHLCV return empty for most markets. |
| **latest_price never set** | sentiment_mean_reversion_enhanced / contrarian_enhanced can’t compute current price. |
| **Liquidity 0 or low** | statistical_arbitrage (10k), orderflow (1k), and others filter out. |
| **Sum of outcome prices ≈ 1.0** | statistical_arbitrage and sum-of-prob arbitrage rarely see an edge. |
| **Time to close** | statistical_arbitrage skips if hours_to_close &lt; 1 or &gt; 168. |
| **No whale/factor data** | Whale and info strategies skip or return empty when factors aren’t set. |

---

## 5. Recommended fixes (in order)

1. **Deploy script** (implemented)
   - When OHLCV rows exist: build **ohlcv_bars** (list of bar-like objects with `.timestamp`, `.close`, etc.) and set **market_data.ohlcv_bars**. (Done: same loop that builds the DataFrame also builds `ohlcv_bars`.)
   - Set **market_data.latest_price**: from first outcome price when we have outcomes; override with last OHLCV close when we have OHLCV. (Done.)
2. **Data**
   - Backfill OHLCV for the markets you run in paper trading so `market_data.ohlcv` (and then `ohlcv_bars`) is populated.
   - Confirm Gamma response includes **liquidity** (and volume) for the level you pass to strategies (event vs market).
3. **Config / code**
   - Lower **statistical_arbitrage** `min_liquidity` (e.g. in config or registration) for testing, or ensure liquidity in the feed.
   - Optionally relax **min_deviation** or time window for testing (still respecting risk).
4. **Diagnostics**
   - Run with **--debug-signals** (or SIG_GEN_DEBUG=1) and add temporary logging of **rejection reason** (e.g. “insufficient_ohlcv”, “low_liquidity”, “no_arbitrage”) so you can see which filter fires per strategy/market.

After the deploy script sets **ohlcv_bars** and **latest_price**, re-run paper trading and re-check the health block and signal counts; then use the doc above to interpret remaining zeros (e.g. liquidity, sum of prices, time to close, whale data).
