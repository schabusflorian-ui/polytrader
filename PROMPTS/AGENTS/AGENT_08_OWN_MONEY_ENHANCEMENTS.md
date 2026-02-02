# Agent 08: Own-Money Enhancements (Maximize Returns vs Other Strategies)

**If I were betting my own money and had to beat other agents, here is what I would change or add.**

---

## Current strategy in one sentence

Agent 08 gates and times entries using category-specific “optimal windows” (sports 4h–1h before event, politics 7d–1d, etc.), skips weak signals near expiry, and recommends exiting before the acceleration phase—all with **fixed thresholds** and **no use of live price path** for timing.

---

## Changes I would make (priority order)

### 1. **Don’t miss high-conviction moves: ENTER on very strong signal before window**

**Risk today:** We always WAIT when we’re before the optimal window, even for very strong signals. By the time the next cycle runs, the move may be done—we leave money on the table.

**Change:** If `signal_score >= 0.85` (or configurable), **ENTER** even when `time_to_close > earliest_entry`, with a note like `strong_signal_early_entry`. Cap size or use a slightly tighter stop to compensate for longer hold.

**Impact:** Fewer missed best trades; more alpha when conviction is high.

---

### 2. **Make all timing thresholds configurable (no magic numbers)**

**Risk today:** 0.5 weak-signal cutoff, 0.4 acceleration minimum, 0.7 “strong wait”, 2h near-expiry are hardcoded. We can’t tune without code changes.

**Change:** Expose in config (or `TimeDecayStrategy` / `EntryTimingOptimizer` constructor):  
`weak_signal_threshold`, `near_expiry_hours`, `acceleration_min_signal`, `strong_signal_early_enter_threshold`, and optionally category window overrides. Run comparison backtests (with vs without optimizer) over different periods and choose values that improve Sharpe and trade count.

**Impact:** Data-driven tuning; repeatable improvement as more data arrives.

---

### 3. **Use OHLCV in the optimizer, not just category**

**Risk today:** Convergence and windows use only category + liquidity. We ignore whether price is already moving toward 0/1, or whether volatility is spiking.

**Change:** When `market_data` (OHLCV) is available:  
- Compute short-horizon trend (e.g. last 5–10 bars) and recent volatility.  
- If price is already converging fast, **tighten** the entry window (enter later) so we don’t overpay.  
- If volatility is high and time is short, **raise** the bar for ENTER (e.g. require higher signal_score) to avoid noise.

**Impact:** Fewer bad entries; better entry levels; harder for others to replicate without the same logic.

---

### 4. **Size down when we enter early (long horizon)**

**Risk today:** We don’t reduce size when expected hold is long. Capital is tied up and opportunity cost is high.

**Change:** From `calculate_position_horizon` (or equivalent), compute expected hold time. Pass a **horizon discount** to Kelly/sizing: e.g. `effective_fraction = base_fraction * min(1.0, target_hold_hours / actual_hold_hours)` so we bet smaller when we’re early.

**Impact:** Better capital efficiency; higher return per dollar-day at risk.

---

### 5. **Log SKIP at INFO and add simple counters**

**Risk today:** SKIP is DEBUG only. We can’t easily see how often we’re skipping and why.

**Change:** Log SKIP at INFO (same shape as WAIT: `market_id`, `reason`). Optionally increment counters (`agent_08_enter`, `agent_08_wait`, `agent_08_skip`) if the stack has a metrics layer.

**Impact:** Audit trail for tuning and for proving to stakeholders that the timing layer is active and sensible.

---

### 6. **Ensure recommended exit is used (or at least enforced)**

**Risk today:** We recommend exit time (e.g. before acceleration) but execution may not use it. Positions can be held into the chaotic final phase.

**Change:** Where orders/positions are managed, pass `recommend_exit_time` (or a “target exit”) into the execution layer so that:  
- Limit/TP orders or scheduled exit logic use it, or  
- At minimum, log and alert when a position is still open past recommended exit.

**Impact:** Lock in the edge we designed (exit before acceleration); avoid tail losses from holding too long.

---

### 7. **Calibrate category windows from historical OHLCV**

**Risk today:** Windows are static (sports 4h–1h, politics 7d–1d, etc.). Real convergence may differ by market and over time.

**Change:** Offline (or periodic) job: for each category, use resolved markets and OHLCV to estimate when price typically starts moving toward resolution and when volatility peaks. Update `TimeDecayAnalyzer.category_windows` (or a config that overrides them) from these estimates.

**Impact:** Windows match reality; fewer WAITs that never get another chance and fewer late entries.

---

### 8. **Slight randomization of “optimal” entry time (anti-crowding)**

**Risk today:** If many agents use similar windows, we all hit the same liquidity at the same time; we get worse fills and more impact.

**Change:** When we ENTER “in optimal window”, add a small random offset (e.g. ±5–15 minutes) to the *effective* entry time we use for sizing or logging, or stagger our orders slightly (e.g. by market_id hash) so we’re not identical to other bots.

**Impact:** Better fills and less visible correlation with other strategies; small but real edge in live execution.

---

## Implementation order (if doing it myself)

| Order | Item                                      | Effort | Expected payoff      |
|-------|-------------------------------------------|--------|----------------------|
| 1     | Strong-signal early ENTER (e.g. ≥0.85)    | Small  | High (catch best trades) |
| 2     | Configurable thresholds                   | Small  | High (tuning)        |
| 3     | Log SKIP at INFO (+ optional counters)    | Small  | Medium (audit/tune)  |
| 4     | Use OHLCV in optimizer (trend/vol)        | Medium | High (better entries) |
| 5     | Horizon-based size discount               | Medium | Medium (capital efficiency) |
| 6     | Wire recommended exit into execution       | Medium | High (lock in edge)  |
| 7     | Calibrate windows from OHLCV              | 1–2 d  | High (accuracy)     |
| 8     | Anti-crowding randomization              | Small  | Low–medium (fills)   |

**Done (1–4):** Strong-signal early ENTER, configurable thresholds, SKIP at INFO, OHLCV high-vol bar. Config: `agent_08_weak_signal_threshold`, `agent_08_near_expiry_hours`, `agent_08_strong_signal_early_enter` in PolymarketTradingSettings; trading loop passes them into EntryTimingOptimizer when set. **Next:** horizon-based size discount, wire recommended exit, calibrate windows from OHLCV, anti-crowding.
