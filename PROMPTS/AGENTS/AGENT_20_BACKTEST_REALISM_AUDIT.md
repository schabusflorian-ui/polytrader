# Agent 20: Backtest Realism Audit

**Mission**: Fix the backtest fill model so it reflects real-world execution constraints. Currently, backtests overstate returns because orders fill at signal price with zero latency and no execution validation.

**Type**: Critical Infrastructure Fix
**Priority**: HIGH — every strategy evaluation depends on honest backtests
**Estimated Effort**: 3-5 days
**Dependencies**: Backtest framework, ExecutionValidator, EdgeDecayModel

---

## Why This Matters

**The Problem:**
External research (22-idea market research review) revealed that our backtest engine has fundamental realism gaps:

1. `latency_ms` parameter in `simulator.py` is **dead code** — stored at line 322 but never read by `simulate_fill()` or anywhere else
2. Orders fill at signal price in the **same timestep** (zero latency, zero slippage)
3. `ExecutionValidator` never runs during backtests — only in live/paper trading
4. `EdgeDecayModel` models 60s microstructure half-life but is **not connected** to the backtest engine
5. `BacktestConfig` has no `latency_ms` field — can't even configure it

**Impact:**
- Any strategy backtested against short-lived edges (spread capture, liquidity farming, sum-of-prob arb) is overstating returns
- We can't distinguish real alpha from fill-model fantasy
- Strategy ranking is unreliable — the "best" backtest strategy may be the most overstated

**Evidence:**
- External analysis measured YES+NO < 1 arb opportunity lifetimes at **median 11ms** on Polymarket
- Our `ExecutionValidator` uses a 90-second staleness threshold — that's 8,000x larger than the measured edge lifetime
- Arb windows compressed from 12.3s (2024) to 2.7s (2026) — backtests that worked in 2024 won't work now

---

## Pre-Load These Files

**Read ALL of these before writing any code:**

1. `src/polytrader/backtest/simulator.py` — The fill model. Find `latency_ms`, understand `simulate_fill()` and how orders are matched against OHLCV data
2. `src/polytrader/backtest/engine.py` — Constructs Simulator (lines 136-143). Understand `BacktestConfig` and what parameters flow through
3. `src/polytrader/execution/execution_validator.py` — Understand staleness checks, spread validation, slippage estimation. This runs in live but NOT in backtests
4. `src/polytrader/risk/polymarket/edge_decay_model.py` — Models edge half-life by type (microstructure: 30-90s, statistical: 3-15min). Currently disconnected from backtest
5. `src/polytrader/core/latency_tracker.py` — Robust nanosecond latency infrastructure exists but not connected to backtest calibration
6. `docs/ref/GOTCHAS.md` — Check for related gotchas (G-010 etc.)
7. `reports/analysis/market_research_review_2026-03-06.md` — Section P1 for full context

---

## Deliverables

### 1. Wire Up `latency_ms` in Simulator

**File**: `src/polytrader/backtest/simulator.py`

Currently `latency_ms` is stored but never used. Fix so that:

```python
class Simulator:
    """
    After fix: Orders placed at time T fill at time T + latency_ms.

    Fill price = OHLCV bar at T + latency_ms, NOT at signal bar.
    If latency_ms spans into next bar, use next bar's open price.
    If no next bar available, order is MISSED (unfilled).
    """

    def simulate_fill(
        self,
        order: BacktestOrder,
        bars: list[OHLCVBar],
        current_bar_index: int,
    ) -> Optional[BacktestFill]:
        """
        Fill logic with latency:
        1. Signal generated at bars[current_bar_index].timestamp
        2. Order arrives at exchange at timestamp + latency_ms
        3. Fill price = bar that contains arrival time
        4. If arrival time > next bar open, use next bar's open (conservative)
        5. If no bars available at arrival time, order is UNFILLED
        """
```

**Key decisions:**
- Default `latency_ms` = 500 (conservative — 500ms covers API call + Polygon tx)
- Configurable via `BacktestConfig.latency_ms`
- For OHLCV bars > 5min: latency impact is negligible, can skip (optimization)
- For OHLCV bars <= 5min: latency is material, must apply

### 2. Add `ExecutionValidator` to Backtest Path

**File**: `src/polytrader/backtest/engine.py`

Currently `ExecutionValidator` only runs in live/paper. Add optional backtest integration:

```python
class BacktestConfig:
    """Add these fields."""
    latency_ms: int = 500
    use_execution_validator: bool = True  # NEW
    execution_validator_mode: str = "backtest"  # "backtest" uses historical spreads

class BacktestEngine:
    """
    When use_execution_validator=True:
    1. Before filling, check spread from OHLCV bar (high - low as proxy)
    2. Apply slippage estimate based on order size vs typical bar volume
    3. Reject fills where estimated slippage > configured threshold
    4. Log rejection reasons for analysis
    """
```

**Don't over-engineer:** The backtest ExecutionValidator should be simpler than the live one. Key checks:
- Spread sanity (is the market tradeable at this timestamp?)
- Volume sanity (is there enough volume for our order size?)
- Price staleness (has price moved since signal?)

### 3. Connect `EdgeDecayModel` to Backtest

**File**: `src/polytrader/risk/polymarket/edge_decay_model.py` + `src/polytrader/backtest/engine.py`

Currently the edge decay model exists but doesn't affect backtest fills:

```python
class BacktestEngine:
    """
    After signal generation, apply edge decay:
    1. Classify signal's edge type (microstructure, statistical, temporal, etc.)
    2. Calculate expected edge remaining at fill time (signal_time + latency_ms)
    3. Adjust expected return by decay factor
    4. If remaining edge < minimum threshold, skip the trade

    This prevents backtests from capturing edges that would have
    decayed before execution in reality.
    """
```

### 4. Backtest Comparison Report

**File**: `scripts/analysis/backtest_realism_comparison.py`

Run ALL existing strategies through both OLD fill model (zero latency) and NEW fill model (500ms latency + execution validation). Output comparison:

```
Strategy                  | Old Sharpe | New Sharpe | Delta  | Verdict
spread_capture            | 2.1        | 0.3        | -85%   | OVERSTATED
whale_following           | 1.8        | 1.6        | -11%   | ROBUST
insider_signal            | 2.0        | 1.7        | -15%   | ROBUST
statistical_arbitrage     | 1.5        | 0.4        | -73%   | OVERSTATED
correlation_arbitrage     | 1.2        | 1.0        | -17%   | ROBUST
...
```

This report tells us which strategies actually work and which were fill-model fantasies.

---

## Technical Constraints

- **Backward compatible**: Old backtests must still work with `latency_ms=0, use_execution_validator=False`
- **No new dependencies**: Use existing numpy/pandas, no new packages
- **Performance**: Latency simulation should add < 5% to backtest runtime
- **Deterministic**: Same config + same data = same results (no randomness in fill model)

---

## Success Metrics

- [ ] `latency_ms` is functional (non-zero latency changes backtest results)
- [ ] `BacktestConfig` accepts `latency_ms` and `use_execution_validator` parameters
- [ ] `ExecutionValidator` checks run during backtest when enabled
- [ ] `EdgeDecayModel` adjusts expected returns based on fill delay
- [ ] Comparison report generated for all active strategies
- [ ] At least one strategy shows >50% Sharpe reduction with realistic fills (validates the fix matters)
- [ ] Information-based strategies (whale, insider) show <20% Sharpe reduction (validates our thesis)
- [ ] All existing tests pass with default config (backward compatible)
- [ ] New unit tests cover: latency fill logic, cross-bar fills, unfilled orders, edge decay adjustment

---

## Gotchas

- **G-010**: CLOB `/prices-history` works for open markets only. Historical OHLCV data uses `startTs`/`endTs` WITHOUT `interval` (mutually exclusive)
- **Don't add randomness**: Fill models must be deterministic for reproducibility. Use fixed latency, not random jitter
- **OHLCV resolution matters**: At 1-hour bars, 500ms latency is noise. At 1-minute bars, it's 0.8% of the bar. At 5-second bars (if we had them), it's 10%. Scale the impact appropriately
- **Volume is the real constraint**: On illiquid markets, even zero-latency fills are unrealistic if order size > 10% of bar volume

---

## Getting Help

- Backtest infrastructure: `src/polytrader/backtest/` (simulator.py, engine.py, config files)
- Execution validation: `src/polytrader/execution/execution_validator.py`
- Edge decay: `src/polytrader/risk/polymarket/edge_decay_model.py`
- Research context: `reports/analysis/market_research_review_2026-03-06.md` (Section P1)
- Common traps: `docs/ref/GOTCHAS.md`
