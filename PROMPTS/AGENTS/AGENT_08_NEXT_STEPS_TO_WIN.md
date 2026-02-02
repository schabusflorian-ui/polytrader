# Agent 08: Next Steps to Win the Competition

**Owner**: Agent 08 (Time Decay & Convergence)  
**Goal**: Maximize this agent’s contribution so it clearly improves results vs other agents.

---

## 1. Prove impact with a backtest (do first)

**Why**: Without numbers, the agent’s value is only theoretical. A backtest with vs without the timing gate shows capital efficiency and risk/return.

**What’s in place**:
- `BacktestConfig.use_entry_timing_optimizer` — set `True` to gate orders by ENTER/WAIT/SKIP.
- `EntryTimingOptimizer` and `TimeDecayAnalyzer` accept optional `as_of_time` so the backtest uses simulated time, not wall-clock.

**What to do**:
1. Run the same backtest twice (same strategies, dates, capital):
   - **Baseline**: `use_entry_timing_optimizer=False`
   - **Agent 08**: `use_entry_timing_optimizer=True`
2. Compare: total return, Sharpe, max drawdown, number of trades, win rate.
3. Document the delta (e.g. “Agent 08: +X% Sharpe, −Y% drawdown, Z% fewer trades”) in a short report or the dashboard.

**Script**: `scripts/backtest/backtest_agent_08_timing_impact.py` runs both and prints a short comparison (see below).

---

## 2. Ensure Agent 08 is on in the competition

**Why**: If the competition environment doesn’t enable the optimizer, this agent has no effect.

**What to do**:
- Set `USE_ENTRY_TIMING_OPTIMIZER=true` (or the equivalent in your config) in the environment used for the competition run.
- Confirm at startup: the trading loop logs `entry_timing_optimizer_enabled` when Agent 08 is active.

---

## 3. Make timing decisions auditable

**Why**: WAIT/SKIP need to be visible so you can tune thresholds and show that the agent is active.

**What’s in place**:
- WAIT is logged at INFO (`signal_deferred`, `market_id`, `reason`, `wait_until`).
- SKIP is logged at DEBUG (`signal_skipped_timing`).

**What to do**:
- For competition or tuning, consider logging SKIP at INFO as well so you can count and inspect skipped signals without changing log level.
- Optionally add a small metrics counter (e.g. `agent_08_enter_count`, `agent_08_wait_count`, `agent_08_skip_count`) if you have a metrics pipeline.

---

## 4. Tune thresholds with data

**Why**: Current thresholds (e.g. signal_score &lt; 0.5 + time_to_close &lt; 2h → SKIP, “earliest entry” windows per category) are heuristic. Data-driven tuning can improve ENTER/WAIT/SKIP.

**What to do**:
- Run the comparison backtest over different periods; try small changes to:
  - Weak-signal SKIP rule (e.g. 0.5 → 0.45 or 0.55).
  - Category windows in `TimeDecayAnalyzer.category_windows`.
- Pick the set that improves Sharpe or drawdown without collapsing trade count.

---

## 5. (Optional) Data-driven convergence calibration

**Why**: Convergence rates and entry windows are currently fixed per category. Fitting them to historical OHLCV would make timing more accurate and harder for others to replicate.

**What to do**:
- Use `OHLCVBarRepository` (or equivalent) to compute, per category:
  - How fast price moves toward 0/1 in the last N hours before resolution.
  - When volume and volatility peak before resolution.
- Feed these into `TimeDecayAnalyzer` (e.g. override or extend `calculate_convergence_rate` / category windows) so ENTER/WAIT/SKIP use estimated convergence instead of static defaults.

---

## Priority order

| Priority | Action                               | Effort  |
|----------|--------------------------------------|---------|
| 1        | Run comparison backtest, document delta | 1 run + short doc |
| 2        | Ensure `USE_ENTRY_TIMING_OPTIMIZER=true` in competition | Config only |
| 3        | Log SKIP at INFO or add metrics      | Small code change |
| 4        | Threshold tuning (signal/category)   | A few backtest runs |
| 5        | Data-driven convergence calibration  | 1–2 days |

Do **1** and **2** first so the agent is both measurable and active in the competition.

---

## Paper trading: strategies registered and working

**Registration:**
- **TradePlanner** registers `time_decay_strategy` (Agent 08) in its strategy registry on init (with orderflow, value_hunter, sentiment, arbitrage, etc.). No separate `register_agent_08.py` run is required for the planner used in paper/live.
- **HRPTradePlanner** (used by `deployment/paper_trading.py`) now accepts `entry_timing_optimizer` and passes it to its base TradePlanner, so Agent 08 ENTER/WAIT/SKIP timing is applied when paper trading runs via deploy.

**To run paper trading with Agent 08:**
1. Set `USE_ENTRY_TIMING_OPTIMIZER=true` (or equivalent in your config). Deploy reads this and creates `EntryTimingOptimizer` (with optional threshold overrides) and passes it to `HRPTradePlanner`.
2. Run paper trading via `deployment/deploy.py` (e.g. phase `paper_trading`) or pass an `HRPTradePlanner` that was built with `entry_timing_optimizer=EntryTimingOptimizer(...)`.

**Validation:**
- `scripts/validation/validate_paper_trading_agent08.py` — one-shot check: TradePlanner + EntryTimingOptimizer, `time_decay_strategy` in registry, `plan_trades` runs. Requires `aiosqlite` for SQLite async.
- `tests/integration/test_paper_trading_agent08.py` — same checks plus HRP path: `HRPTradePlanner(entry_timing_optimizer=..., enable_hrp=False)` has `time_decay_strategy` and runs `plan_trades`.
