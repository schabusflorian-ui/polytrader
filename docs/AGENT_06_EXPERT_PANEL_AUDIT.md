# Agent 06: Expert Panel Audit Report

**Scope:** Market Maker Agent (Agent 06) — strategies, OrderbookAnalyzer, design, and implementation.

**Panel:** Maureen O'Hara (market microstructure theory, liquidity, price discovery), Joel Hasbrouck (order flow, VPIN/toxicity, empirical), Lawrence Harris (practitioner execution, spread capture, Trading and Exchanges).

**Goal:** Performance improvement and practical insights; not academic sophistication.

**Artifacts reviewed:**
- [AGENT_06_market_maker.md](../PROMPTS/AGENTS/AGENT_06_market_maker.md) — agent prompt, risk controls, bias requirements
- [AGENT_06_ORDERBOOK_INTELLIGENCE.md](../PROMPTS/AGENTS/AGENT_06_ORDERBOOK_INTELLIGENCE.md) — orderbook spec and deliverables
- [AGENT_06_OWN_MONEY_ENHANCEMENTS.md](../PROMPTS/AGENTS/AGENT_06_OWN_MONEY_ENHANCEMENTS.md) — enhancement list (partially implemented)
- Code: [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py), [spread_capture_strategy.py](../src/polytrader/signals/polymarket/strategies/spread_capture_strategy.py), [liquidity_farming_strategy.py](../src/polytrader/signals/polymarket/strategies/liquidity_farming_strategy.py), [bonding_strategy.py](../src/polytrader/signals/polymarket/strategies/bonding_strategy.py), [orderbook_analyzer.py](../src/polytrader/signals/polymarket/orderbook_analyzer.py), [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py)

---

## Part 1: Independent Reviews

### 1.1 Maureen O'Hara — Market Microstructure Theory, Liquidity, Price Discovery

**Lens:** Liquidity provision, spread, inventory risk, and whether the design is true market making or directional.

**Findings**

- **Spread capture design:** SpreadCaptureStrategy checks spread (min 1%, max 10% configurable), inventory cap (max_inventory, default $10k), and rebate-adjusted spread. It does **not** require minimum depth on **both** bid and ask. In thin books, quoted spread can look acceptable until execution; one-sided depth leads to adverse selection or inability to exit. **Performance impact:** Stuck positions or worse fills when the book is one-sided.
- **Direction vs market making:** OrderFlowStrategy is **directional** (BUY on strong bid imbalance + positive flow, SELL on strong ask imbalance + negative flow). It is not two-sided quoting; it takes a view. SpreadCapture and LiquidityFarming are closer to market making (spread capture, inventory limits) but direction is still set heuristically (e.g. LONG if mid &lt; 0.5 in SpreadCapture). **Performance impact:** Inventory can build on one side; no explicit skew to manage inventory.
- **Inventory limits:** All four strategies have per-market or per-position caps (OrderFlow via risk controls; SpreadCapture/LiquidityFarming/Bonding via max_inventory or equivalent). Registration uses min_liquidity=50k for OrderFlow and SpreadCapture, 10k for Bonding, 100 for LiquidityFarming. **Good:** Caps prevent runaway exposure. **Weakness:** LiquidityFarming min_liquidity=100 in registration is very low; capital can go to thin venues. **Performance impact:** LiquidityFarming may face worse execution in low-liquidity names.
- **Two-sided depth:** No strategy computes or requires min_bid_depth and min_ask_depth from the orderbook. OrderbookAnalyzer provides total_depth and imbalance_ratio but strategies do not enforce minimum depth on each side. **Performance impact:** Same as above — fill quality and exit capability at risk in one-sided books.
- **Bonding time window:** BondingStrategy uses configurable min/max hours to close (default 6–24h). For near-certain plays, 6h is still a long window; probability can flip in the last hours. OWN_MONEY_ENHANCEMENTS suggests 3–12h for production. **Performance impact:** Holding bonding positions into the chaotic final phase increases tail risk.

**Summary (O'Hara):** The system mixes directional flow trading (OrderFlow) with spread-capture-style strategies. Main gaps: no two-sided depth requirement for spread capture, and LiquidityFarming can operate in very thin markets. Inventory limits are present but inventory skew (quote adjustment) is not. Bonding window could be tightened for performance.

---

### 1.2 Joel Hasbrouck — Order Flow, VPIN/Toxicity, Empirical Signal Quality

**Lens:** Order flow toxicity, informed trading, and whether signals use flow information correctly.

**Findings**

- **Flow toxicity at entry:** OrderFlowStrategy calls `orderbook_analyzer.calculate_flow_toxicity(market.id, outcome.id)` in `_generate_entry_signal` and skips entry when `toxicity_score > max_toxicity_for_entry` (default 0.4). **Good:** Reduces adverse selection. **Performance impact:** Fewer bad entries when flow is informed.
- **Flow toxicity at exit:** OrderFlowStrategy exits when `toxicity_score > toxicity_exit_threshold` (default 0.6) in `_check_exit_conditions`; exit_reason is "toxicity_spike" and toxicity_score is in metadata. **Good:** Cuts losses when adverse selection spikes. **Performance impact:** Preserves capital when flow turns toxic.
- **VPIN implementation:** OrderbookAnalyzer.calculate_flow_toxicity uses volume-bucketed order imbalance (VPIN-style), adverse selection probability, and trade imbalance; combines into toxicity_score. Requires at least 20 recent trades. **Good:** Empirical, implementable. **Weakness:** Returns None if insufficient trades; OrderFlow then does not filter on toxicity for that market. **Performance impact:** In low-activity markets, toxicity filter is effectively off.
- **Informed score:** OrderFlow requires `informed_score >= min_informed_score` (0.6) or else requires `imbalance_ratio >= strong_imbalance_ratio` (3.0). OrderbookAnalyzer.detect_informed_trading uses large-order stability, flow consistency, predictive power, and low regret. **Good:** Combines imbalance with informed-trading signal. **Performance impact:** Reduces noise when flow is not informed.
- **Slippage not in signals:** OrderbookAnalyzer produces slippage_100 and slippage_1000 in OrderbookSignals. OrderFlowStrategy and SpreadCaptureStrategy do **not** attach slippage to signal metadata; sizing/execution layers therefore cannot reduce size when slippage would eat edge. **Performance impact:** Over-sizing in thin books; edge eroded by execution cost.
- **LiquidityFarming and toxicity:** LiquidityFarmingStrategy does not call calculate_flow_toxicity; it filters on spread and volume only. In toxic markets it can still provide liquidity and earn spread on paper while losing to adverse selection. **Performance impact:** Farming P&amp;L can be unstable in informed venues.

**Summary (Hasbrouck):** Toxicity is correctly used in OrderFlow (entry and exit). Main gaps: slippage is computed but not passed to sizing; LiquidityFarming does not filter on toxicity; when trade count is low, toxicity is unavailable and the filter is bypassed.

---

### 1.3 Lawrence Harris — Practitioner Execution, Spread Capture, Risk Controls

**Lens:** Execution robustness, risk controls, configurable thresholds, and production readiness.

**Findings**

- **Configurable thresholds:** OrderFlowStrategy accepts 14 constructor parameters (toxicity, imbalance, informed score, signal strength, confidence, spread, targets, stop loss); SpreadCapture, Bonding, and LiquidityFarming accept min/max spread, inventory, time windows, probability, edge. Registration passes these via default_config. **Good:** No magic numbers; tuning possible without code changes. **Performance impact:** Enables data-driven tuning.
- **Production registration:** register_agent06_strategies uses min_liquidity=50000 for OrderFlow and SpreadCapture, min_probability=0.90 and 6–24h for Bonding, and full default_config for OrderFlow (toxicity 0.4/0.6, imbalance 2.0/3.0, etc.). **Good:** TESTING-era ultra-permissive values removed. **Weakness:** SpreadCapture still uses class constant MAX_SPREAD_PCT in one place (line 186) instead of self.max_spread_pct; minor inconsistency. **Performance impact:** Small; config is correct at registration.
- **Risk controls:** OrderFlow: -5% stop, +2% take-profit (from target_profit_min), 4h time exit. SpreadCapture: -5% stop, +2% take-profit, 4h. LiquidityFarming: -3% stop, +1.5% take-profit. Bonding: -2% stop, +1% take-profit. All fixed per strategy; no volatility- or liquidity-adjusted bands. **Good:** Consistent and tight for market making. **Performance impact:** In high-vol markets, -5% may be hit often; in low-vol, +2% may be slow to reach.
- **Recommended exit not wired:** OrderFlow generates exit signals (imbalance_neutralized, opposing_flow, wide_spread, toxicity_spike) and attaches exit_reason to metadata. There is no documented handoff of recommend_exit_time or exit_reason to the execution layer for scheduled exit or alerts. **Performance impact:** Positions may be held past the point the strategy would exit; edge from exit logic may not be enforced.
- **Slippage and sizing:** OrderbookAnalyzer exposes slippage_100 and slippage_1000; strategies do not put expected slippage for intended size into signal metadata. Kelly/sizing layer cannot reduce size when slippage would consume edge. **Performance impact:** Execution cost not reflected in position size; edge overstated.
- **Anti-crowding:** No randomization of entry/quote time or stagger by market_id in the reviewed code. If multiple agents use the same windows, fills can be worse. **Performance impact:** Small but real; basis points left on the table.

**Summary (Harris):** Thresholds are configurable and registration is production-oriented. Main gaps: recommended exit is not wired to execution; slippage is not used in sizing; risk controls are one-size-fits-all per strategy; no anti-crowding.

---

## Part 2: Joint Review

**Synthesis**

- All three agree: **flow toxicity** is correctly applied in OrderFlow (entry &lt; 0.4, exit &gt; 0.6); this is the right direction for adverse selection.
- All three agree: **two-sided depth** is missing — SpreadCapture (and any spread-capture logic) should require minimum bid and ask depth, not just spread and total liquidity.
- All three agree: **slippage** is computed in OrderbookAnalyzer but not passed to sizing or execution; strategies do not attach slippage to signal metadata. Edge can be eroded by execution cost.
- All three agree: **LiquidityFarming** does not filter on flow toxicity and has low min_liquidity (100) in registration; it can farm in toxic or very thin markets.
- O'Hara and Harris: **Recommended exit** (exit_reason / recommend_exit_time) is not wired to execution; the strategy's exit logic may not be enforced by the execution layer.
- Harris and Hasbrouck: **Fixed risk controls** (-5%, +2%, 4h, etc.) are simple and consistent but do not scale with volatility or liquidity; tuning could improve PnL profile.

**Tensions**

- **O'Hara:** Prefers tighter two-sided depth and possibly shorter bonding window. **Harris:** Agrees on depth; bonding window can stay 6–24h if backtest supports it. **Resolution:** Add two-sided depth; make bonding window configurable and tune with data (e.g. 3–12h if evidence supports).
- **Hasbrouck:** Wants toxicity filter in LiquidityFarming. **O'Hara:** Agrees; farming in toxic venues is inconsistent with market-making risk management. **Resolution:** Add optional toxicity check (e.g. skip if toxicity &gt; 0.5) to LiquidityFarming.

**Priorities (agreed, by performance impact)**

1. **Two-sided depth:** Require min_bid_depth and min_ask_depth in SpreadCapture (and optionally OrderFlow) so we do not trade in one-sided books.
2. **Slippage in sizing:** Attach expected slippage (for intended size) to signal metadata from OrderbookAnalyzer; sizing/execution layer uses it to cap size or prefer limit levels.
3. **Wire recommended exit:** Pass exit_reason or recommend_exit_time from OrderFlow (and other strategies with exit logic) to execution so that exits are enforced or at least logged/alerted when overdue.
4. **LiquidityFarming toxicity and liquidity:** Add flow toxicity filter (e.g. skip if toxicity &gt; 0.5) and raise or make configurable min_liquidity in registration (e.g. 25k) so farming avoids toxic or very thin markets.
5. **Bonding window:** Make time window configurable (already done); consider 3–12h as production default if backtest shows better win rate.

---

## Part 3: Audit Report

### 3.1 Executive Summary

Agent 06 implements four market-making-oriented strategies (OrderFlow, SpreadCapture, LiquidityFarming, Bonding) with configurable thresholds, flow toxicity filtering in OrderFlow, maker rebates, and production registration defaults. The main performance limits are: (1) no two-sided depth requirement, so spread capture can trade in one-sided books; (2) slippage is computed but not used in sizing, so execution cost can erode edge; (3) recommended exit is not wired to execution; (4) LiquidityFarming does not filter on toxicity and can run in thin or toxic venues. Top improvements: add two-sided depth checks, pass slippage to sizing, wire exit recommendations to execution, and add toxicity and liquidity filters to LiquidityFarming.

### 3.2 Issues (Concrete Problems)

| # | Issue | Location / Strategy | Performance impact |
|---|--------|----------------------|--------------------|
| 1 | SpreadCapture does not require minimum depth on both bid and ask | spread_capture_strategy.py; no min_bid_depth/min_ask_depth | One-sided books lead to bad fills or inability to exit; adverse selection. |
| 2 | Slippage (slippage_100, slippage_1000) not passed to sizing or signal metadata | OrderbookAnalyzer produces it; OrderFlow/SpreadCapture do not attach to signals | Sizing does not adapt to depth; edge eroded by execution cost. |
| 3 | Recommended exit (exit_reason, recommend_exit_time) not wired to execution layer | OrderFlow _check_exit_conditions; execution integration | Positions may be held past strategy-defined exit; tail losses. |
| 4 | LiquidityFarming does not filter on flow toxicity | liquidity_farming_strategy.py | Farming in toxic venues; adverse selection and unstable PnL. |
| 5 | LiquidityFarming min_liquidity=100 in registration | register_agent06_strategies.py | Capital can go to very thin markets; worse execution. |
| 6 | SpreadCapture uses class constant MAX_SPREAD_PCT in one branch | spread_capture_strategy.py line 186 | Minor; config override may not apply there. |
| 7 | OrderFlow BUY signal metadata still uses TARGET_PROFIT_MIN/STOP_LOSS in one place | orderflow_strategy.py (BUY signal metadata) | Inconsistency with instance attributes; config may not apply. |
| 8 | Toxicity unavailable when trade count &lt; 20 | OrderbookAnalyzer.calculate_flow_toxicity returns None | In low-activity markets, toxicity filter is bypassed; no protection. |
| 9 | Fixed risk controls (-5%, +2%, 4h) for all OrderFlow/SpreadCapture; no vol adjustment | get_risk_controls_for_signal | High-vol markets may stop out often; low-vol may rarely hit target. |

### 3.3 Weaknesses (Structural / Design Gaps)

- **No two-sided depth check:** SpreadCapture and OrderFlow do not require minimum depth on each side of the book. Total depth and imbalance are used but not per-side depth; one-sided books are not filtered out.
- **Slippage computed but not used in sizing:** OrderbookAnalyzer provides slippage_100 and slippage_1000; strategies do not attach expected slippage for intended size to signal metadata. The execution/sizing layer cannot reduce size when slippage would eat edge.
- **Recommended exit not wired to execution:** OrderFlow (and any strategy with exit logic) produces exit signals and metadata (exit_reason, toxicity_score) but there is no specified handoff to the execution layer for scheduled exit or alerting when a position is open past recommended exit.
- **LiquidityFarming has no toxicity or category concentration cap:** It filters on spread and volume only; it can concentrate in toxic or correlated categories (e.g. many crypto markets) without a cap.
- **Bonding time window 6–24h:** For near-certain plays, 6h to close is still long; probability can move sharply in the last hours. Tighter window (e.g. 3–12h) is configurable but not default.
- **No anti-crowding:** No randomization of entry/quote time or stagger by market; all agents may hit the same liquidity at the same time, worsening fills.
- **Risk controls are fixed per strategy:** Stop, take-profit, and time exit do not scale with volatility or liquidity; one-size-fits-all can be suboptimal across different market types.

### 3.4 Areas for Improvement (Performance-Focused, Ordered by Impact)

**High impact**

1. **Two-sided depth in SpreadCapture (and optionally OrderFlow):** From market_data.orderbook, compute bid depth and ask depth (e.g. sum of size within 1–2% of mid). Require min_bid_depth and min_ask_depth (e.g. $5k each or configurable). Skip when either side is below threshold. Improves fill quality and exit capability; reduces adverse selection in one-sided books.
2. **Slippage in signal metadata and sizing:** In OrderFlow and SpreadCapture, attach expected slippage for intended size (from OrderbookAnalyzer slippage curve or slippage_100/1000) to signal metadata. Execution or Kelly layer uses it to cap size or prefer limit orders so that slippage stays below a target. Preserves edge and improves execution.
3. **Wire recommended exit to execution:** Where orders/positions are managed, pass recommend_exit_time or exit_reason from OrderFlow (and other strategies with exit logic) into the execution layer. Use it for limit/TP orders or scheduled exit; at minimum log and alert when a position is still open past recommended exit. Locks in the edge from exit logic and avoids tail losses.
4. **LiquidityFarming: toxicity filter and min_liquidity:** Call OrderbookAnalyzer.calculate_flow_toxicity for each candidate market; skip when toxicity_score &gt; 0.5 (configurable). In register_agent06_strategies, set min_liquidity for LiquidityFarming to a sensible production value (e.g. 25k) or pass via default_config. Reduces adverse selection and poor execution in thin/toxic venues.

**Medium impact**

5. **Bonding time window:** Consider default min_hours_to_close=3, max_hours_to_close=12 for production (configurable). Run backtest to validate win rate and drawdown vs 6–24h. Reduces exposure to last-hour chaos.
6. **LiquidityFarming category concentration cap:** Cap the number of markets per category (e.g. max 4 of 10 in same category) to avoid regime blow-ups. Requires context or registry of active farming markets by category.
7. **Fix SpreadCapture/OrderFlow constant slip:** Replace remaining MAX_SPREAD_PCT with self.max_spread_pct in SpreadCapture; ensure BUY signal metadata in OrderFlow uses self.target_profit_min and self.stop_loss_pct everywhere. Ensures config overrides apply consistently.
8. **Volatility- or liquidity-adjusted risk controls:** Allow stop/target or time exit to scale with recent volatility or liquidity (ex-ante only). E.g. wider stop in high vol; shorter time exit in thin books. Requires clear ex-ante definition and backtest.

**Lower impact**

9. **Anti-crowding:** Add small random offset to entry/quote time or stagger by market_id so that Agent 06 does not hit the same liquidity as other bots at the same time. Improves fills by a few basis points.
10. **Toxicity when trade count is low:** When calculate_flow_toxicity returns None (e.g. &lt; 20 trades), consider a conservative default (e.g. treat as toxic and skip) or require a minimum trade count for OrderFlow entry. Reduces risk in very thin, unobserved books.

**Excluded (no clear performance rationale)**

- Adding more microstructure metrics (e.g. additional VPIN variants) without evidence they improve Sharpe or drawdown.
- Changing bias/roadblock rules (e.g. using resolution outcomes or future data).
- Academic refinements to toxicity formula without backtest support.

---

## References

- [AGENT_06_market_maker.md](../PROMPTS/AGENTS/AGENT_06_market_maker.md) — Agent prompt, risk controls, bias requirements.
- [AGENT_06_ORDERBOOK_INTELLIGENCE.md](../PROMPTS/AGENTS/AGENT_06_ORDERBOOK_INTELLIGENCE.md) — Orderbook spec and deliverables.
- [AGENT_06_OWN_MONEY_ENHANCEMENTS.md](../PROMPTS/AGENTS/AGENT_06_OWN_MONEY_ENHANCEMENTS.md) — Enhancement list (partially implemented).
- [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py), [spread_capture_strategy.py](../src/polytrader/signals/polymarket/strategies/spread_capture_strategy.py), [liquidity_farming_strategy.py](../src/polytrader/signals/polymarket/strategies/liquidity_farming_strategy.py), [bonding_strategy.py](../src/polytrader/signals/polymarket/strategies/bonding_strategy.py), [orderbook_analyzer.py](../src/polytrader/signals/polymarket/orderbook_analyzer.py), [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py) — Strategy and analyzer implementation.
- [BIAS_PREVENTION_GUIDE.md](BIAS_PREVENTION_GUIDE.md) — Bias rules.
- [STRATEGY_RISK_CONTROL_GUIDE.md](STRATEGY_RISK_CONTROL_GUIDE.md) — Risk control implementation.
