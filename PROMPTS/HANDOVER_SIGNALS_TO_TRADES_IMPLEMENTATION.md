# Handover: Signals → Trades Implementation Agent

**You are the implementation agent for “signals not converting to orders” in paper trading.** This prompt gives you context, done work, and concrete tasks to implement.

---

## Goal

Paper trading on Railway produces many signals but **0 orders / 0 trades**. The break is **`plan_trades()` returning 0 orders**, so `execute_planned_trades()` is never called. Your job is to implement the changes that allow paper trading to place orders when signals pass validation, by making execution and entry-timing thresholds configurable (and optionally relaxing them for paper).

---

## What’s Already Done (Do Not Redo)

- **Root-cause flow traced:** SignalPipeline → plan_trades → filter_markets → factor filter → generate_signals_sync → aggregate → per-signal gates (strength, entry timing, ExecutionValidator, signal_to_order) → planned_orders.
- **Log analysis on Railway:** Dominant rejection reasons are **spread_too_wide**, **price_too_high**, and **signal_deferred** (`before_optimal_window_strong_signal`). Orderbook coverage is mostly fine (61/69 pairs with recent orderbook).
- **Checklist and parameters documented:** `docs/audit/SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md` (sections 3 “Act on findings”, 6 “Parameters and knobs”).
- **Diagnostic scripts in place:** `scripts/diagnostic/plan_trades_one_cycle.py`, `scripts/diagnostic/check_orderbook_coverage_for_signals.py`.

---

## Key Files

| Purpose | Path |
|--------|------|
| **Checklist (read first)** | `docs/audit/SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md` |
| ExecutionValidator (spread/price checks) | `src/polytrader/execution/execution_validator.py` |
| TradePlanner (builds ExecutionValidator, hardcoded params) | `src/polytrader/signals/polymarket/trade_planner.py` (c. 140–167) |
| Entry timing (Agent 08) | `src/polytrader/signals/polymarket/entry_timing_optimizer.py` |
| Settings / config schema | `src/polytrader/core/config.py` (Agent 08: `use_entry_timing_optimizer`, `agent_08_*`) |
| Deployment (builds planners, EntryTimingOptimizer) | `deployment/deploy.py` (c. 94–117) |
| Trading loop (builds TradePlanner, EntryTimingOptimizer) | `src/polytrader/orchestration/trading_loop.py` (c. 220–255) |

---

## Implementation Tasks (Pick and Implement in Order)

### 1. Make ExecutionValidator parameters config-driven (paper vs live)

- **Current state:** In `trade_planner.py`, `ExecutionValidator` is constructed with **hardcoded** values: `max_spread_pct=10.0`, `min_execution_price=0.03`, `max_execution_price=0.97`, `min_net_edge_pct=1.5`, etc.
- **Task:** Add optional settings in `core/config.py` (e.g. `execution_validator_max_spread_pct`, `execution_validator_max_execution_price`, `execution_validator_min_net_edge_pct`). Default them to the current values so behavior is unchanged when unset. Pass these from config into wherever `TradePlanner` is constructed (or into `TradePlanner` so it can pass them into `ExecutionValidator`). Ensure **TradePlanner** (and any HRP/baseline planner that holds a planner) receives and uses these when building `ExecutionValidator`.
- **Paper-only:** In Railway (or env) config for **paper**, set e.g. `execution_validator_max_spread_pct=20` and/or `execution_validator_max_execution_price=0.98` only for paper. Do **not** change production/live defaults without explicit approval.

### 2. Entry timing: allow paper to get more orders (config already exists)

- **Current state:** `use_entry_timing_optimizer` and `agent_08_strong_signal_early_enter` (and other Agent 08 fields) exist in `core/config.py`. Deployment reads them and builds `EntryTimingOptimizer` in `deploy.py`. Signals with score in [0.7, 0.85) get **WAIT** (`before_optimal_window_strong_signal`).
- **Task (choose one or both):**
  - **Option A:** Document in the checklist that for paper, setting `agent_08_strong_signal_early_enter=0.7` (via env/config) reduces WAITs and allows those signals to ENTER. Ensure deployment and trading loop actually pass this into `EntryTimingOptimizer` (already done in `deploy.py`; verify `trading_loop.py` passes the same settings).
  - **Option B:** Add a **paper-only** setting, e.g. `paper_disable_entry_timing_optimizer: bool = False`, and when True (and in paper mode), pass `entry_timing_optimizer=None` so paper sees no WAIT/SKIP from timing. Implement only if product agrees that disabling timing for paper is acceptable.

### 3. (Optional) DEBUG logging for rejections

- **Task:** In `ExecutionValidator.validate()`, when rejecting with `spread_too_wide` or `price_too_high`, log at INFO (or DEBUG) the actual `estimate.spread_cost_pct` and `estimate.execution_price` so operators can confirm thresholds vs market conditions. Keep log volume low (one line per rejection).

---

## Constraints (Do Not Break)

1. **CLAUDE.md:** Ask before changing trading logic or production config. You may implement the **mechanism** (config-driven validator params, paper-only entry timing flag) and leave the **values** to be set by env/config.
2. **Defaults:** Any new config must default to current behavior so existing deployments are unchanged.
3. **Live/production:** Do not relax ExecutionValidator or entry timing for **live** without explicit approval. Paper-only overrides are the goal.
4. **Tests:** Add or update unit tests for TradePlanner/ExecutionValidator when you add config (e.g. that validator receives and uses overrides when provided).

---

## Do First

1. **Read** `docs/audit/SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md` (full context, especially sections 3 and 6).
2. **Read** `TradePlanner` construction in `trade_planner.py` (ExecutionValidator c. 147–157) and where `TradePlanner` is instantiated (`deployment/deploy.py`, `orchestration/trading_loop.py`).
3. **Confirm** entry: `grep -r "TradePlanner(" --include="*.py"` and `ExecutionValidator(` to see all call sites before adding config.
4. **Implement** task 1 (config-driven ExecutionValidator), then task 2 (entry timing doc or paper-only disable). Task 3 is optional.
5. **Run** `scripts/diagnostic/plan_trades_one_cycle.py` with paper DB/config after your change and confirm Planned orders > 0 when thresholds are relaxed (or document the env vars needed).

---

## Success Criteria

- ExecutionValidator limits (spread, execution price, min net edge) can be overridden via config; paper can use looser values without code change.
- Entry timing for paper is either documented (agent_08_strong_signal_early_enter) or optionally disabled via a paper-only flag.
- Default behavior unchanged when new settings are unset. Tests pass. Checklist in `SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md` updated if you add new settings or env vars.
