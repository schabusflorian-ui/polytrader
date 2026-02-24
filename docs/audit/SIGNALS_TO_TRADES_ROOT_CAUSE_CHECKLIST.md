# Signals → trades root cause: investigation checklist

**Context:** Paper trading on Railway shows many signals but 0 orders / 0 trades. The break is `plan_trades()` returning 0 orders, so `execute_planned_trades()` is never called. Diagnostics and scripts are in place; this checklist is the **next steps** to find and fix the cause.

---

## Recommended order of work

1. Enable INFO (or DEBUG) on **paper-trading** and capture logs for 1–2 signal_generation cycles; confirm `planned_count=0` and which log lines appear (`signal_rejected_execution_validation`, `trade_planning_completed`, etc.).
2. Query DB: for markets with signals in last 12h, check orderbook_snapshots coverage (run `check_orderbook_coverage_for_signals.py`). Optionally check factor scores via **GET /health/diagnostic** (`factor_scores` and `warning`).
3. If **no_orderbook** dominates: fix orderbook availability or outcome_id/key alignment; optionally add a paper-only fallback only if acceptable for risk.
4. If **net_edge** or **strength** dominates: adjust thresholds for paper or add logging to confirm distribution.
5. If **signal_to_order** returns None: fix markets dict or bet sizing; add targeted logs where `process_signal` returns None.

---

## 1. Capture logs (Railway)

- Set **RAILWAY_LOG_LEVEL=INFO** (or DEBUG) for the **paper-trading** service.
- Let 1–2 signal-generation cycles run.
- Confirm in logs:
  - `signal_generation_started` / `signal_generation_completed` (or `_failed`)
  - **No** `orders_planned` when the issue occurs → confirms `plan_trades()` returns 0 orders.
- Look for:
  - `trade_planning_completed` with `planned_count=0` and skip counters (`no_signals_generated`, `signals_below_threshold`, `signals_rejected`, etc.).
  - `signal_rejected_execution_validation` with `rejection_reason=` (e.g. `no_orderbook`, `no_liquidity`, `spread_too_wide`, `net_edge`).
- For **markets_after_all_filters** and **factor filter** details, set **LOG_LEVEL=DEBUG** (logs `markets_after_all_filters`, `no_markets_passed_factor_filter`, `markets_filtered_by_factors`).

**Factor scores (plan_trades can return empty without them):**

- Call **GET /health/diagnostic** (or query `market_factor_scores`). If `factor_scores.total == 0` or `factor_scores.warning` is set, plan_trades may run in degraded mode (unfiltered markets) but strategies that require factor scores will not produce signals.

---

## 2. Run diagnostics against Railway DB

Use **Railway DATABASE_URL** (or same DB the paper-trading service uses).

**Orderbook coverage for signal markets (last 12h):**

```bash
DATABASE_URL="<railway_db_url>" python3 scripts/diagnostic/check_orderbook_coverage_for_signals.py
```

- If most pairs show **Without recent orderbook** → ExecutionValidator is likely rejecting as `no_orderbook`; fix orderbook collection or outcome_id/key alignment.

**One-shot plan_trades cycle (skip counters + order count):**

```bash
DATABASE_URL="<railway_db_url>" python3 scripts/diagnostic/plan_trades_one_cycle.py
```

- Prints `Planned orders: N` and skip counters from the last run.
- If `N == 0`, run with `LOG_LEVEL=INFO` and check logs for `signal_rejected_execution_validation` and `rejection_reason`.

---

## 3. Act on findings

| If the main cause is… | What to do |
|----------------------|------------|
| **no_orderbook** | Ensure orderbook-collection covers signal markets; align `market_id`/`outcome_id` with how signals store them. Optionally add a paper-only fallback (skip execution validation when orderbook missing, use outcome price) only if acceptable for risk. |
| **spread_too_wide** | ExecutionValidator `max_spread_pct=10%` in TradePlanner. Relax for paper (e.g. 15–20%) via config if desired; see section 6. |
| **price_too_high** / **price_too_low** | ExecutionValidator `max_execution_price=0.97`, `min_execution_price=0.03`. Adjust via config for paper if needed; see section 6. |
| **net_edge &lt; 1.5%** | Lower threshold for paper (e.g. 0.5%) or log net edge distribution; confirm spread/fee assumptions. |
| **signals_below_threshold** | Log strength distribution; consider lowering `min_signal_strength` for paper or logging first N aggregated signals. |
| **signal_deferred** (e.g. `before_optimal_window_strong_signal`) | EntryTimingOptimizer: lower `agent_08_strong_signal_early_enter` (e.g. 0.7) or set `use_entry_timing_optimizer=False` for paper; see section 6. |
| **signal_to_order returns None** | Log when market not in dict, bet size 0, or risk rejects; ensure markets dict is populated for all signal `market_id`s. |
| **Entry timing WAIT/SKIP for all** | Log timing decisions; consider disabling or relaxing entry_timing_optimizer for paper. |

---

## 4. References

- **Plan:** `.cursor/plans/root_cause_signals_to_trades_8f257dd8.plan.md` (flow, gates, likely causes).
- **Scripts:** `scripts/diagnostic/plan_trades_one_cycle.py`, `scripts/diagnostic/check_orderbook_coverage_for_signals.py`.
- **Planner:** Skip counters exposed on `TradePlanner._last_plan_trades_skip_counters` and `_last_plan_trades_timings` after `plan_trades()`.
- **ExecutionValidator:** `get_orderbook(market_id, outcome_id)` → `OrderbookSnapshotRepository.get_latest()`; rejects with `no_orderbook`, `no_liquidity`, `orderbook_stale`, `spread_too_wide`, `net_edge`, etc. (see `execution_validator.py`).

---

## 5. Plan execution summary

- **Flow traced:** SignalPipeline → plan_trades → filter_markets → filter_by_factor_score (min_score=60, degraded mode keeps markets if no factors) → per-market generate_signals_sync + persist → aggregate → per-signal gates (strength, entry timing, ExecutionValidator.validate, signal_to_order) → planned_orders. If 0 orders, execute_planned_trades is not called.
- **Logging confirmed:** `trade_planning_completed` (planned_count, skip counters), `signal_rejected_execution_validation` (rejection_reason), `DIAGNOSTIC_aggregation_result`, `aggregation_complete` (planned_orders_so_far).
- **Diagnostics verified:** `check_orderbook_coverage_for_signals.py` and `plan_trades_one_cycle.py` run successfully; plan_trades_one_cycle prints Planned orders and skip counters and suggests check_orderbook_coverage when 0 orders.
- **Next:** Run these steps against Railway (logs + DB) to identify the dominant rejection reason (e.g. no_orderbook, orderbook_stale, net_edge) and apply the fix from section 3.
- **Log analysis (Railway):** Dominant rejection reasons observed: **spread_too_wide**, **price_too_high**, and **signal_deferred** (`reason=before_optimal_window_strong_signal`). See section 6 for where these are controlled and how to adjust for paper.

---

## 5b. New log review (post–Option B deploy)

**What the new logs show:**

- **Signals are flowing:** `signal_generation_completed`, signals persisted, aggregation runs, `trade_planning_completed` with `markets_processed` and `signals_rejected`/deferred.
- **Planned count still 0:** All signals are either **rejected** by ExecutionValidator or **deferred** by EntryTimingOptimizer, so `planned_count=0` and no orders reach `execute_planned_trades`.

**Dominant causes in the new logs:**

| Log pattern | Cause | Where it’s set |
|-------------|--------|----------------|
| `signal_rejected_execution_validation` … `rejection_reason="spread_too_wide"` | ExecutionValidator: `estimate.spread_cost_pct > max_spread_pct` (default 10%) | `ExecutionValidator` in `execution_validator.py`; limit from `TradePlanner` via `execution_validator_max_spread_pct` (default 10). |
| `signal_deferred` … `reason=before_optimal_window` or `before_optimal_window_strong_signal` | EntryTimingOptimizer: we’re *before* the optimal entry window; strong signals in [0.7, 0.85) get WAIT with `before_optimal_window_strong_signal` | `entry_timing_optimizer.py`: `time_to_close > earliest_entry` and `signal_score` in [0.7, 0.85) or &lt; 0.7. |

**Next steps:**

1. **Quick paper fix (recommended):** On the **paper-trading** service set:
   - `EXECUTION_VALIDATOR_MAX_SPREAD_PCT=20` (allow wider spreads, e.g. 20%).
   - Either `AGENT_08_STRONG_SIGNAL_EARLY_ENTER=0.7` (treat strong signals as early-entry) or `PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true` (disable entry timing for paper).
2. **Inspect actual values:** In logs, search for `execution_validation_rejected` with `rejection_reason="spread_too_wide"` to see `spread_cost_pct` and `max_spread_pct`. For deferred: `signal_deferred` shows `wait_until` (window start).
3. **Optional diagnostics:** Run `check_orderbook_coverage_for_signals.py` (Railway DB) to confirm orderbooks exist for signal markets; run `plan_trades_one_cycle.py` with `LOG_LEVEL=INFO` to see skip counters and any other rejection reasons.

---

## 5c. 100% stale subscription_health_check regression (post–Option B)

**What’s happening:** After deploying Option B (market_id normalization in `record_message`), logs can still show `subscription_health_check` with `stale_percentage: 100` (e.g. 24/24 or 32/32 stale). That indicates heartbeats are still not matching the registered subscription IDs.

**Likely cause:** Option B normalizes **incoming** wire `condition_id` (0x…) to numeric before calling `record_message`. If `MarketRepository.resolve_to_db_market_id(condition_id)` returns **None** (market not in DB, or not yet canonicalized), we **skip** `record_message` and only log DEBUG `heartbeat_skip_unresolved_market`. So the 24/32 **registered** IDs (numeric, from arbitrage handler) never receive a heartbeat → 100% stale.

**How to confirm:** After deploy, look for **INFO** log `heartbeat_skipped_unresolved_market` (throttled every 5 min) with `total_skips` and `hint=...`. If present, resolution is failing for wire condition_ids.

**Options:**

| Action | Effect |
|--------|--------|
| **Disable realtime arbitrage on trading loop** | Set `POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false` on paper-trading. Removes duplicate WebSocket and `subscription_health_check` from that service. No code change. |
| **Fix resolution on Railway** | Ensure arbitrage markets have `condition_id` in DB and numeric `id` (canonicalized). Run data-collection/discovery so `market_aliases` / `markets.condition_id` are populated. Then Option B resolution will succeed and heartbeats will match. |
| **Keep DEBUG for a short run** | Set `LOG_LEVEL=DEBUG`, capture `heartbeat_skip_unresolved_market` (wire_id) and/or `heartbeat_auto_registered` (subscription_id) to confirm ID mismatch. |

**Code change (this session):** Throttled INFO log `heartbeat_skipped_unresolved_market` added in `realtime_ingestion.py` when we skip heartbeat due to unresolved condition_id, so Railway logs at INFO show the cause without DEBUG.

---

## 6. Parameters and knobs (from log analysis)

After running `plan_trades_one_cycle.py` with `LOG_LEVEL=INFO` on Railway, the main rejection reasons were:

| Rejection reason | Where it's set | Default value | Paper-trading adjustment |
|------------------|----------------|---------------|--------------------------|
| **spread_too_wide** | `TradePlanner` → `ExecutionValidator` (config-driven) | `max_spread_pct=10.0` (10%) | Set `EXECUTION_VALIDATOR_MAX_SPREAD_PCT=20` (or 15–20) for paper if markets are liquid but wide. |
| **price_too_high** | Same `ExecutionValidator` | `max_execution_price=0.97` | Set `EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE=0.98` (or 0.99) for paper if desired. |
| **price_too_low** | Same | `min_execution_price=0.03` | Set `EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE` only if intentionally trading extreme prices in paper. |
| **net_edge** | Same | `min_net_edge_pct=1.5` | Set `EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT` (e.g. 1.0) for paper if needed. |
| **signal_deferred** (`before_optimal_window_strong_signal`) | `EntryTimingOptimizer` in `src/polytrader/signals/polymarket/entry_timing_optimizer.py` | Signal score in [0.7, 0.85) → WAIT | **Option A:** Set `AGENT_08_STRONG_SIGNAL_EARLY_ENTER=0.7` so those signals ENTER early. **Option B:** Set `PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true` (paper-only) to disable entry timing entirely. |

**ExecutionValidator (trade_planner.py):** Validator limits are **config-driven**. Optional env vars (defaults = current behavior when unset): `EXECUTION_VALIDATOR_MAX_SPREAD_PCT`, `EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE`, `EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE`, `EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT`. See `core/config.py` and [ENVIRONMENT_VARIABLES.md](../ENVIRONMENT_VARIABLES.md).

**Entry timing (Agent 08):** Controlled by `use_entry_timing_optimizer` and optional overrides in `core/config.py`: `agent_08_weak_signal_threshold`, `agent_08_near_expiry_hours`, `agent_08_strong_signal_early_enter`. For paper to reduce WAITs: set `AGENT_08_STRONG_SIGNAL_EARLY_ENTER=0.7`; or set `PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER=true` (paper-only) to disable timing. Deployment and trading loop use these when building `EntryTimingOptimizer`. Default early-enter threshold in code is `STRONG_SIGNAL_EARLY_ENTER_THRESHOLD = 0.85`; WAIT for “strong signal before window” uses `STRONG_WAIT_THRESHOLD = 0.7`.
