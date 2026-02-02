# Agent 06: Audit Remediation Plan

Addresses findings from [AGENT_06_EXPERT_PANEL_AUDIT.md](AGENT_06_EXPERT_PANEL_AUDIT.md). Ordered by impact; implementation is code-focused where possible.

---

## Phase 1: High impact (implement in code)

### 1.1 Two-sided depth in SpreadCapture
- **Issue:** No minimum depth on both bid and ask; one-sided books cause bad fills.
- **Change:** In `SpreadCaptureStrategy`:
  - Add constructor params `min_bid_depth`, `min_ask_depth` (optional, default e.g. 5000).
  - In `analyze()`, use `orderbook.bid_depth` and `orderbook.ask_depth` (or compute from `orderbook.bids`/`asks` if needed). Skip when either is below threshold. Log when skipped due to one-sided depth.
- **Files:** [spread_capture_strategy.py](../src/polytrader/signals/polymarket/strategies/spread_capture_strategy.py), [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py) (optional config).

### 1.2 Slippage in signal metadata
- **Issue:** OrderbookAnalyzer produces slippage_100/slippage_1000; strategies do not attach to signals; sizing cannot adapt.
- **Change:** In `OrderFlowStrategy`, attach `slippage_100` and `slippage_1000` from `ob_signals` to entry signal metadata (and optional `expected_slippage_for_size` if we have an intended size). Downstream Kelly/sizing can read metadata to cap size.
- **Files:** [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py).

### 1.3 Recommend exit time in signal metadata
- **Issue:** Exit reason exists but recommend_exit_time is not passed to execution.
- **Change:** In `OrderFlowStrategy`: (1) For **entry** signals, add `recommend_exit_at` to metadata (e.g. now + 4h from risk control). (2) For **exit** signals, add `recommend_exit_at` = now so execution knows to exit immediately. Document in audit or execution layer that consumers should use `recommend_exit_at` and `exit_reason` for scheduled exit or alerts.
- **Files:** [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py). Execution wiring: document only unless execution service has a clear extension point.

### 1.4 LiquidityFarming: toxicity filter and min_liquidity
- **Issue:** No flow toxicity filter; min_liquidity=100 in registration.
- **Change:** (1) In `LiquidityFarmingStrategy`, inject optional `OrderbookAnalyzer`; before generating a signal, call `calculate_flow_toxicity(market.id, outcome_id)`; skip if toxicity_score > max_toxicity (default 0.5, configurable). (2) In `register_agent06_strategies`, set `min_liquidity=Decimal("25000")` for LiquidityFarming.
- **Files:** [liquidity_farming_strategy.py](../src/polytrader/signals/polymarket/strategies/liquidity_farming_strategy.py), [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py).

---

## Phase 2: Fix constant slips and config consistency

### 2.1 SpreadCapture: use instance max_spread_pct
- **Issue:** Line 186 uses `self.MAX_SPREAD_PCT` (class constant).
- **Change:** Use `self.max_spread_pct`.
- **Files:** [spread_capture_strategy.py](../src/polytrader/signals/polymarket/strategies/spread_capture_strategy.py).

### 2.2 OrderFlow: use instance attrs everywhere
- **Issue:** BUY signal metadata uses `TARGET_PROFIT_MIN`/`STOP_LOSS`; spread/exit logic uses `MAX_SPREAD_PCT`/`MIN_SIGNAL_STRENGTH` in places.
- **Change:** Replace with `self.target_profit_min`, `self.stop_loss_pct`, `self.max_spread_pct`, `self.min_signal_strength` throughout.
- **Files:** [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py).

### 2.3 LiquidityFarming: use instance max_inventory_per_market
- **Issue:** One branch uses `self.MAX_INVENTORY_PER_MARKET`; should use instance attr.
- **Change:** Use `self.max_inventory_per_market`. Also fix `self.MIN_SPREAD_PCT` to `self.min_spread_pct` if present.
- **Files:** [liquidity_farming_strategy.py](../src/polytrader/signals/polymarket/strategies/liquidity_farming_strategy.py).

---

## Phase 3: Conservative defaults and registration

### 3.1 OrderFlow: treat None toxicity as toxic (configurable)
- **Issue:** When `calculate_flow_toxicity` returns None (&lt; 20 trades), entry is allowed; no protection in thin books.
- **Change:** Add `treat_none_toxicity_as_toxic: bool = True`. When toxicity is None and this is True, skip entry (log "toxicity_unknown_skip"). When False, keep current behavior.
- **Files:** [orderflow_strategy.py](../src/polytrader/signals/polymarket/strategies/orderflow_strategy.py), [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py).

### 3.2 Bonding: tighter default time window
- **Issue:** 6–24h is long for near-certain plays; audit suggests 3–12h for production.
- **Change:** In `register_agent06_strategies`, set Bonding `min_hours_to_close=3.0`, `max_hours_to_close=12.0` in default_config (keep configurable).
- **Files:** [register_agent06_strategies.py](../src/polytrader/signals/polymarket/strategies/register_agent06_strategies.py).

---

## Phase 4: Documentation only (execution wiring)

### 4.1 Document recommend_exit_at for execution layer
- **Issue:** Execution layer does not yet consume recommend_exit_at or exit_reason.
- **Change:** Add a short note in audit doc or in [STRATEGY_RISK_CONTROL_GUIDE.md](STRATEGY_RISK_CONTROL_GUIDE.md) / execution README: signals may include `recommend_exit_at` and `exit_reason`; execution should use them for scheduled exit or alerting when a position is open past recommend_exit_at. No code change in execution in this pass unless there is an obvious extension point.

**Implementation note (done):** OrderFlowStrategy now attaches to **entry** signals `recommend_exit_at` (ISO timestamp, e.g. now + 4h) and to **exit** signals `recommend_exit_at` (now) and `exit_reason`. The execution layer (e.g. execution service, signal-to-order pipeline, or position monitor) should:
- Read `signal.metadata.get("recommend_exit_at")` and `signal.metadata.get("exit_reason")` when processing orders/positions.
- Use `recommend_exit_at` for scheduled exit (limit/TP or time-based exit) or at minimum log/alert when a position is still open past that time.
- Use `exit_reason` for attribution and for immediate exit when the signal is an exit signal (direction FLAT).

---

## Deferred (medium/lower impact, or larger scope)

- **LiquidityFarming category concentration cap:** Requires context or registry of active farming markets by category; defer.
- **Volatility-adjusted risk controls:** Ex-ante vol scaling for stop/target; needs design and backtest; defer.
- **Anti-crowding (random stagger):** Implemented — OrderFlow entry signals now include `recommend_entry_after` = now + random(0, 120) seconds so execution can stagger orders.
- **SpreadCapture slippage from OrderbookAnalyzer:** Would require injecting OrderbookAnalyzer into SpreadCapture and calling analyze_order_book; defer to keep scope contained.

---

## Implementation order

1. Fix constant slips (2.1, 2.2, 2.3) — quick, no behavior change.
2. Two-sided depth in SpreadCapture (1.1).
3. Slippage in OrderFlow metadata + toxicity None = skip (1.2, 3.1).
4. Recommend exit time in OrderFlow metadata (1.3).
5. LiquidityFarming toxicity + min_liquidity (1.4).
6. Bonding window default (3.2).
7. Doc execution wiring (4.1).
