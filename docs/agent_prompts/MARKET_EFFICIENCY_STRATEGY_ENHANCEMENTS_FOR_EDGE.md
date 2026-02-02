# Market Efficiency Strategy – Enhancements to Maximise Returns (If Betting Own Money)

**Purpose**: Concrete changes to beat other strategies by concentrating edge, sizing correctly, and avoiding traps.

---

## 1. Philosophy: Where This Strategy Should Win

- **Value strategies** bet on mispricing vs. “true” probability.  
- **Momentum strategies** bet on continuation.  
- **This strategy** should win by:
  - Trading only where **inefficiency is real and exploitable** (not just “low efficiency score”).
  - **Timing** entry/exit so edge is captured before others or before resolution noise.
  - **Sizing** by edge strength and regime, not by a flat confidence formula.
  - **Avoiding** regimes where bots/HFT dominate or where edge is illusory.

If I were betting my own money, I would treat “efficiency” as a **filter for where to play**, and “edge + timing + sizing” as the **source of alpha**.

---

## 2. Specific Enhancements

### 2.1 Edge Concentration (Fewer, Better Bets)

**Current behaviour**:  
Thresholds (e.g. `efficiency_threshold=0.6`, `min_priority=0.55`) allow many marginal markets.

**Change**:

- **Tighten entry** so only **clear** inefficiency and **high priority** are traded:
  - `efficiency_threshold`: 0.6 → **0.50** (only clearly inefficient).
  - `min_priority`: 0.55 → **0.65** (only high-priority opportunities).
- **Add a “edge size” gate**:  
  Require **deviation vs adaptive threshold** to be meaningful, e.g.  
  `|deviation| >= 1.5 * adaptive_threshold` (not just `>= adaptive_threshold`).  
  So we only trade when price is **meaningfully** away from recent mean.
- **Optional**: Cap number of **simultaneous** positions per strategy (e.g. top 5 by edge × priority).  
  Concentrate capital in the best ideas instead of spreading across many weak ones.

**Rationale**: More bets in grey zones increase noise and execution cost; fewer, higher-conviction bets improve risk-adjusted returns.

---

### 2.2 Sizing by Edge and Regime (Not Flat Confidence)

**Current behaviour**:  
Confidence is built from priority, efficiency, volatility scale, and optional orderbook boost, then capped (e.g. 0.95).  
Position sizing elsewhere may use this as a single “strength” input.

**Change**:

- **Explicit edge magnitude** in the signal:
  - Store `edge_pct = |deviation|` (and optionally `expected_mean_reversion_pct` from horizons).
  - Downstream sizing (e.g. Kelly or fractional Kelly) should use:
    - **Edge**: from this strategy = expected mean reversion (or deviation) and win rate from backtests.
    - **Odds**: from current price (e.g. 0.45 → 0.55 is different from 0.10 → 0.20).
- **Regime-dependent scaling**:
  - **INEFFICIENT**: full size (e.g. 1.0).
  - **SEMI_EFFICIENT**: reduced size (e.g. 0.6–0.7).
  - **EFFICIENT / BOT_DOMINATED / MANIPULATED**: no trade (already in place); if any leak, size = 0.
- **Volatility scaling**:  
  Keep existing high-vol scale (e.g. 0.7) but make it **explicit** in metadata so execution/sizing can use it (e.g. reduce size further when vol is very high).

**Rationale**: Flat confidence across regimes and edge sizes leaves money on the table in best setups and risks too much in marginal ones. Sizing by edge and regime directly targets higher Sharpe.

---

### 2.3 Time-to-Close and Theta (Stricter Windows)

**Current behaviour**:  
`min_time_to_close_hours=6`, `max_time_to_close_hours=168` (7 days).  
So we avoid very last 6 hours but can trade up to 7 days out.

**Change**:

- **Narrow the “sweet spot”** using backtests:
  - e.g. **24–96 hours** to resolution (1–4 days):  
    enough time for mean reversion, not so long that theta and news dominate.
  - Keep **min_time_to_close_hours ≥ 6** (or raise to 8–12 if backtest shows last-day noise).
- **Category-specific windows** (if data supports it):
  - Sports: tighter (e.g. 12–72 hours) – event-driven.
  - Politics / macro: can allow longer (e.g. 24–120 hours).
- **Optional**: Add **max_hold_hours** in strategy (e.g. exit after 48–72 hours if not in profit), so we don’t ride mean reversion into resolution chaos.

**Rationale**: Too close to resolution = noise and execution risk; too far = theta and other strategies dominate. Concentrating in the best window improves expectancy.

---

### 2.4 Multi-Horizon Alignment (Stricter and Richer)

**Current behaviour**:  
Horizons (10, 20, 40), median deviation, “agree count” (e.g. ≥ 3 horizons agree on direction).

**Change**:

- **Stronger agreement**:  
  Require **all** horizons that have enough data to agree on direction (or at least 2/3 of them), not just a fixed count.  
  Reduces false signals when one horizon is an outlier.
- **Magnitude alignment**:  
  Not only “same sign” but “similar magnitude” across horizons (e.g. deviation from each SMA in the same ballpark).  
  If 10-bar is -8% and 40-bar is -1%, treat with caution (regime change or outlier).
- **Weight by horizon**:  
  Give more weight to **medium** horizon (e.g. 20) as compromise between noise (10) and lag (40).  
  e.g. `deviation = 0.2 * dev_10 + 0.5 * dev_20 + 0.3 * dev_40` and then apply threshold to this weighted deviation.
- **Optional**: Add a **trend filter** – e.g. if 40-bar is strongly trending (no mean reversion in backtest), skip or reduce size.

**Rationale**: Stricter and weighted multi-horizon reduces whipsaws and focuses on high-quality mean reversion.

---

### 2.5 Volatility and Regime (Sharper Filters)

**Current behaviour**:  
High vol (e.g. ≥ 0.15) scales confidence by 0.7.  
Stable regime provider avoids whipsaw.

**Change**:

- **Hard cut-off at extreme vol**:  
  If volatility (e.g. 20-bar) is above a **higher** threshold (e.g. 0.25), **no trade** (return empty result).  
  In those regimes, mean reversion is less reliable; better to sit out.
- **Regime confirmation**:  
  Keep stable regime (e.g. 15 min, N consecutive runs).  
  Optionally **require** that the **previous** regime was not INEFFICIENT (avoid “first bar” of a new regime as entry).
- **Volatility percentile**:  
  If we have history, only trade when **current vol is below the 80th percentile** for that market (or category).  
  Avoid trading the tail vol events.

**Rationale**: Volatility is a major driver of mean-reversion failure; tightening vol filters protects capital when it matters most.

---

### 2.6 Orderbook and Liquidity (Use When Present, Don’t Rely)

**Current behaviour**:  
Optional orderbook imbalance boost in INEFFICIENT regime (e.g. 1.05 multiplier).

**Change**:

- **Keep optional**:  
  When orderbook is available and reliable, use it to **boost** confidence (e.g. 1.05) when imbalance aligns with direction; when it **contradicts**, **reduce** confidence (e.g. 0.92) instead of neutral.
- **Liquidity filter**:  
  Even if efficiency says “inefficient”, require **minimum** depth or volume (e.g. from orderbook or OHLCV volume) so we can exit without moving the market.  
  Reject or down-rank if liquidity is too low.
- **Don’t require orderbook**:  
  Strategy must remain profitable when orderbook is missing; use it only as an overlay.

**Rationale**: Orderbook improves edge when available; liquidity ensures we can realise that edge. Neither should be a single point of failure.

---

### 2.7 Temporal and Time-Decay Integration (Explicit)

**Current behaviour**:  
Temporal pattern and time-decay strategies exist separately; market efficiency strategy does not explicitly use “best hour” or “best days to resolution”.

**Change**:

- **Entry time filter** (optional):  
  Use temporal backtest results (e.g. “best 4-hour window UTC”) as a **soft filter**:  
  boost confidence (e.g. 1.05) when current time is in the best window; slightly reduce (e.g. 0.95) when in the worst.  
  Don’t block trades outside the best window.
- **Days-to-resolution bands**:  
  Use time-decay backtest (e.g. “best returns 2–3 days before resolution”) to **rank** opportunities:  
  same edge and priority, prefer markets in the “sweet spot” (e.g. 2–3 days out).  
  Could be a small confidence multiplier (e.g. 1.0 in sweet spot, 0.95 outside).
- **Unify in one “Efficiency + Timing” score**:  
  Combine efficiency score, priority, time-to-close band, and (if available) temporal/time-decay score into a single **composite score** for ranking and sizing.  
  Ensures we bet more on “inefficient + right time” and less on “inefficient + wrong time”.

**Rationale**: Efficiency identifies *where* to play; temporal and time-decay identify *when*. Using both improves risk-adjusted returns.

---

### 2.8 Anti-Arbitrage and Bot Avoidance (Keep and Harden)

**Current behaviour**:  
Anti-arbitrage filter skips when opportunity window &lt; min_opportunity_seconds (e.g. 10 s).  
Efficiency scorer classifies BOT_DOMINATED / MANIPULATED and avoids.

**Change**:

- **Keep** these filters; they protect from the worst regimes.
- **Tighten** bot threshold if backtest shows losses in “semi-efficient” with high bot score:  
  e.g. treat **bot_activity_score &gt; 0.5** as no-trade (or size 0), not only when regime is BOT_DOMINATED.
- **Log and monitor** how often we skip due to arbitrage/bot; if skip rate is very high, revisit thresholds so we don’t over-filter good markets.

**Rationale**: One bad regime (HFT/bots) can wipe out many good trades; being strict here is cheap insurance.

---

### 2.9 Backtest-Driven Calibration (Vital for Own Money)

**Current behaviour**:  
Many parameters are set by hand (0.6, 0.55, 6h, 168h, 0.15 vol, etc.).

**Change**:

- **Systematic backtests** for:
  - **Efficiency threshold**: curve of Sharpe vs threshold (0.4, 0.5, 0.6, 0.7); choose threshold where Sharpe is high and stable.
  - **Time-to-close window**: heatmap of returns by (hours_to_close, hold_hours); choose the window and hold that maximise risk-adjusted return.
  - **Multi-horizon weights**: backtest (0.33, 0.33, 0.33) vs (0.2, 0.5, 0.3) vs “all must agree”; pick the rule that improves Sharpe and reduces drawdowns.
  - **Volatility cap**: backtest “no trade if vol &gt; X”; find X that cuts tail losses without losing too much opportunity.
- **Out-of-sample / walk-forward**:  
  Calibrate on one period, test on another; avoid overfitting.
- **Category-specific parameters**:  
  If politics, sports, crypto have different optimal windows or thresholds, encode them (e.g. by category in config) and backtest per category.

**Rationale**: Betting own money requires that thresholds and windows are justified by data, not intuition.

---

### 2.10 Risk Controls and Exit (Align with Edge)

**Current behaviour**:  
Other strategies (e.g. optimal timing, time decay) define stop-loss and take-profit (e.g. -7%, -8%, +18%, +20%).

**Change**:

- **Unified risk controls** for “efficiency + mean reversion”:
  - **Stop-loss**: Tight enough to cut bad entries (e.g. -6% to -8%); consider **trailing** after +X% (e.g. trail from +10% to lock profit).
  - **Take-profit**: Align with **typical** mean reversion move from backtest (e.g. 50th–75th percentile of winning trade size); avoid a fixed +20% if typical edge is 8%.
  - **Time-based exit**: If we use “max hold 48–72h”, enforce it in risk controls (e.g. `time_based_exit_at = entry_time + 72h`).
- **Regime-based stops**:  
  In SEMI_EFFICIENT, consider **tighter** stop (e.g. -5%) and **smaller** target (e.g. +12%) to reflect smaller edge.

**Rationale**: Exits should reflect where edge actually is; misaligned targets increase variance and drawdowns.

---

## 3. Summary: What to Implement First (If Betting Own Money)

| Priority | Enhancement | Why |
|----------|-------------|-----|
| 1 | **Edge concentration** (tighter efficiency + priority + deviation threshold) | Fewer, better bets; less noise. |
| 2 | **Sizing by edge and regime** (explicit edge, regime/vol scaling) | Maximise return per unit risk. |
| 3 | **Time-to-close sweet spot** (e.g. 24–96h) + optional max hold | Focus on highest-expectancy window. |
| 4 | **Stricter multi-horizon** (all agree or weighted deviation) | Fewer false mean-reversion signals. |
| 5 | **Volatility hard cap** (no trade if vol &gt; 0.25) | Avoid worst regimes. |
| 6 | **Backtest-driven calibration** (thresholds, windows, weights) | Parameters justified by data. |
| 7 | **Temporal/time-decay overlay** (best hour, best days to resolution) | Better timing = better fills and edge capture. |
| 8 | **Risk controls aligned with backtest** (target, stop, time exit) | Exits match where edge is. |

---

## 4. What “Beating Other Strategies” Means Operationally

- **vs value**: Don’t compete on “who has the best probability model”; compete on **where** (inefficient only) and **when** (time-to-close + temporal).  
  Let value own “what’s the right price”; we own “when and where we can capture mean reversion.”
- **vs momentum**: We do the opposite (mean reversion). So we must **avoid** momentum regimes (e.g. strong trend in 40-bar) and only trade when our backtests say mean reversion wins.
- **vs other efficiency/timing agents**:  
  Win by **stricter entry** (edge concentration), **better sizing** (edge + regime), and **better calibration** (backtest-driven).  
  Same ideas, but fewer trades, higher quality, and sizing that scales with edge.

If I had to bet my own money, I would implement **edge concentration** and **sizing by edge/regime** first, then **time-window and multi-horizon** tightening, then **backtest calibration** and **risk control alignment**.  
That order maximises impact on risk-adjusted returns while keeping the current architecture intact.
