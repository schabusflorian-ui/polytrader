# Agent 06 (Market Maker): Own-Money Enhancements

**If I were the Market Maker agent and betting my own money to maximise returns and beat the other strategies, here is what I would change or add.**

Focus: **OrderFlow**, **SpreadCapture**, **LiquidityFarming**, **Bonding** — and the **OrderbookAnalyzer** that feeds them.

---

## Current state in one sentence

Agent 06 has four substrategies (order flow, spread capture, liquidity farming, bonding) with fixed thresholds, maker rebate optimisation, and risk controls; **OrderFlow does not use flow toxicity**, and many parameters are hardcoded or set to permissive "TESTING" values in registration.

---

## 1. Use flow toxicity in OrderFlow — avoid adverse selection

**Risk today:** OrderFlowStrategy enters on imbalance + informed score but **does not check flow toxicity**. MicrostructureStrategy uses `calculate_flow_toxicity`; we don’t. When flow is toxic (VPIN high), we are providing liquidity to informed traders and get picked off.

**Change:** In `OrderFlowStrategy._generate_entry_signal`, call `self.orderbook_analyzer.calculate_flow_toxicity(market.id, outcome.id)`. If `toxicity_score > 0.4` (or configurable `max_toxicity_for_entry`), **do not enter**. Optionally reduce confidence when toxicity is in (0.2, 0.4). Add toxicity to exit logic: if toxicity spikes above 0.6, consider exit (like MicrostructureStrategy).

**Impact:** Fewer losses to informed flow; better win rate and Sharpe for OrderFlow.

---

## 2. Make all thresholds configurable (no magic numbers)

**Risk today:** OrderFlow: `MIN_IMBALANCE_RATIO=2.0`, `STRONG_IMBALANCE_RATIO=3.0`, `MIN_INFORMED_SCORE=0.6`, `MIN_SIGNAL_STRENGTH=0.3`, `MIN_CONFIDENCE=0.5`, `MAX_SPREAD_PCT=5.0`. SpreadCapture: `MIN_SPREAD_PCT`, `MIN_LIQUIDITY`, `MAX_INVENTORY`. Bonding: `MIN_PROBABILITY`, `MIN_EDGE`, time window. All hardcoded — can’t tune without code changes.

**Change:** Pass these in via constructor or config (e.g. `OrderFlowStrategy(min_imbalance_ratio=2.0, min_informed_score=0.6, max_toxicity_for_entry=0.4, ...)`). In `register_agent06_strategies`, use config that can be overridden by env or config file. Run backtests over different periods and choose values that improve Sharpe and trade count.

**Impact:** Data-driven tuning; repeatable improvement as more data arrives.

---

## 3. Strong-signal early size-up (OrderFlow)

**Risk today:** We treat all entries that pass the bar equally. When signal_strength and confidence are very high (e.g. imbalance >> 3, informed_score > 0.8), we could allow slightly larger size to capture the best flow-driven moves.

**Change:** In OrderFlow, pass a **strength tier** in signal metadata (e.g. `tier: "strong"` when `imbalance_ratio >= STRONG_IMBALANCE_RATIO` and `informed_score >= 0.75`). Downstream Kelly/sizing can use this to allow a modest size bump (e.g. 1.2x) for strong signals only. Cap the multiplier so we never overbet.

**Impact:** More capital on the highest-conviction orderbook ideas; better alpha when edge is clear.

---

## 4. SpreadCapture: require both sides of the book

**Risk today:** We check spread and liquidity but don’t explicitly require **usable depth on both bid and ask**. In thin books, quoted spread can look fine until we try to fill; then we get adverse selection or can’t exit.

**Change:** In SpreadCaptureStrategy, from `market_data.orderbook` compute bid depth and ask depth (e.g. sum of size within 1–2% of mid). Require `min_bid_depth` and `min_ask_depth` (e.g. $5k each or configurable). If either side is below threshold, skip. Log when skipped due to one-sided depth.

**Impact:** Better fill quality and exit capability; fewer stuck positions.

---

## 5. Bonding: tighten time window and probability bar for “own money”

**Risk today:** Bonding allows 6–24h to close and min_probability 0.90 (or 0.65 in TESTING config). Near resolution, probability can flip fast; 6h is a long window for “near-certain” plays. Registration uses `min_probability=0.65` for testing — too loose for real capital.

**Change:** For production/own-money: use **3–12 hours to close** (or configurable) so we’re closer to resolution and probability is more stable. Keep **min_probability ≥ 0.90** (and do not use 0.65 in production). Optionally add a **max_volume_24h** or **min_liquidity** so we only bond in liquid markets where we can exit if wrong. Make time window and probability thresholds configurable.

**Impact:** Fewer bonding trades that blow up in the last hours; higher win rate on bonding.

---

## 6. LiquidityFarming: cap concentration and use toxicity

**Risk today:** We farm across TARGET_MARKETS (10) with per-market inventory cap but don’t check flow toxicity. In toxic markets we earn spread but lose on adverse selection.

**Change:** (1) For each candidate market, optionally get flow toxicity from OrderbookAnalyzer; **skip markets with toxicity > 0.5**. (2) Cap **category concentration**: e.g. no more than 4 of 10 markets in the same category (crypto/sports/politics) to avoid regime blow-ups. (3) Make TARGET_MARKETS and MAX_INVENTORY_PER_MARKET configurable.

**Impact:** Better diversification and less adverse selection; more stable farming P&L.

---

## 7. OrderbookAnalyzer: expose and use slippage in sizing

**Risk today:** We compute `slippage_100` and `slippage_1000` and put them in OrderbookSignals, but strategies don’t pass them to the execution/sizing layer. Sizing doesn’t adapt to available depth.

**Change:** In OrderFlow and SpreadCapture, attach **expected slippage for intended size** to the signal metadata (e.g. from OrderbookAnalyzer’s slippage curve). Execution or Kelly layer uses this to: (1) reduce size when slippage would eat edge, (2) prefer limit orders at levels that keep slippage below a target. Ensures we don’t over-size into thin books.

**Impact:** Better execution and preserved edge; higher profit factor.

---

## 8. Wire recommended exit from OrderFlow into execution

**Risk today:** OrderFlow has exit logic (imbalance neutralises, opposing flow, target/stop) and risk controls (stop-loss, take-profit, time exit). If the execution layer doesn’t enforce or at least respect “exit before imbalance flips”, we can hold too long and give back gains.

**Change:** Where we generate an exit signal or hit a risk control, pass **recommend_exit_time** or **exit_reason** (e.g. "imbalance_neutralised", "toxicity_spike") to the execution layer. Execution uses it for limit/TP orders or scheduled exit; at minimum log and alert when a position is still open past recommended exit.

**Impact:** Locks in the edge we designed; avoids tail losses from holding into adverse flow.

---

## 9. Replace TESTING defaults in registration with production values

**Risk today:** `register_agent06_strategies` uses `min_liquidity=Decimal("1")` for OrderFlow, SpreadCapture, Bonding and `min_probability=0.65` for Bonding — marked TESTING. For real capital this is too permissive and invites bad venues.

**Change:** Use production defaults: e.g. `min_liquidity=Decimal("50000")` for OrderFlow and SpreadCapture (or per strategy), `min_probability=0.90` for Bonding, and sensible `min_time_to_close_hours` / `max_time_to_close_hours`. Keep TESTING overrides only in a separate config or env (e.g. `AGENT06_TESTING_MODE=true`).

**Impact:** Capital only in markets that meet our real risk and liquidity standards.

---

## 10. Anti-crowding: stagger quote refresh or entry time

**Risk today:** If many agents run the same spread/orderflow logic on the same cycle, we all hit the same liquidity at the same time — worse fills and more impact.

**Change:** Add a **small random offset** to the effective entry/quote time (e.g. ±30s to ±2 min) per market, or stagger by `market_id` hash so we’re not identical to other bots. Use it only for when we place or refresh quotes, not for signal logic.

**Impact:** Better fills and less visible correlation with other market makers; small but real execution edge.

---

## Implementation order (if doing it myself)

| Order | Item | Effort | Expected payoff |
|-------|-----|--------|------------------|
| 1 | Flow toxicity filter in OrderFlow (entry + exit) | Small | High (avoid adverse selection) |
| 2 | Configurable thresholds (all four strategies) | Small | High (tuning) |
| 3 | Production defaults in register_agent06 (no TESTING) | Small | High (capital safety) |
| 4 | SpreadCapture: require min depth both sides | Small | Medium (fill quality) |
| 5 | Bonding: tighter time window + min_prob 0.90 | Small | Medium (win rate) |
| 6 | Slippage in signal metadata → sizing/execution | Medium | High (preserve edge) |
| 7 | LiquidityFarming: toxicity filter + concentration cap | Medium | Medium (stability) |
| 8 | Strong-signal size tier (OrderFlow) | Small | Medium (alpha on best ideas) |
| 9 | Wire OrderFlow recommended exit to execution | Medium | High (lock in edge) |
| 10 | Anti-crowding stagger | Small | Low–medium (fills) |

I would implement **1**, **2**, and **3** first (toxicity, configurable thresholds, production registration). Then run a comparison backtest and paper trading with the new defaults, and add **6** and **9** (slippage in sizing, exit wiring) next.

---

## One-sentence summary

**As the Market Maker agent with my own money: filter OrderFlow on flow toxicity, make every threshold configurable and use production defaults in registration, require two-sided depth for SpreadCapture, tighten Bonding’s time and probability bar, use slippage in sizing, wire recommended exits into execution, and add a small anti-crowding stagger so we don’t compete with ourselves.**
