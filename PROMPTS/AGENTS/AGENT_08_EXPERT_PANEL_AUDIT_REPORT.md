# Agent 08 Expert Panel Audit — Full Report

**Panel:** Robin Hanson, Justin Wolfers, Eric Zitzewitz  
**Process:** Phase 1 (independent memos) → Phase 2 (joint synthesis) → Phase 3 (audit report).  
**Focus:** Performance improvement (returns, Sharpe, capital efficiency). No sophistication-only recommendations.

---

## Phase 1: Independent memos

### Expert 1 — Robin Hanson (George Mason)

**Strengths**
1. **Category-specific windows** align with how information flows: sports have sharp pre-event convergence, politics slow. The design respects that prediction markets aggregate information at different speeds by market type.
2. **ENTER/WAIT/SKIP** creates a clear decision surface and avoids over-trading when edge is uncertain or timing is poor. That reduces noise trading and capital waste.
3. **Strong-signal early ENTER (≥0.85)** reduces the risk of missing high-conviction moves when the system would otherwise always WAIT; it balances “wait for optimal window” with “don’t leave alpha on the table.”
4. **Exit before acceleration** (recommend_exit_time) is conceptually right: the final convergence phase is noisy and often zero-sum; exiting earlier locks in edge and reduces variance.
5. **Configurable thresholds** allow tuning without code changes, which supports iterative improvement as data accumulates.

**Weaknesses / risks**
1. **Static category windows** (sports 4h–1h, politics 7d–1d) are not calibrated to actual Polymarket data. If real convergence differs (e.g. sports move earlier, politics later), the strategy will WAIT or ENTER at wrong times and hurt performance.
2. **WAIT does not recheck:** When the optimizer returns WAIT with recommended_time, the system logs and skips. There is no guarantee the same market is re-evaluated at recommended_time, so many WAITs effectively become “skip forever,” losing good trades.
3. **No use of information flow:** The design does not incorporate news/event timing (e.g. debate start, injury report). In prediction markets, convergence often spikes around events; ignoring that leaves timing suboptimal.
4. **Recommended exit is not enforced:** recommend_exit_time is computed but execution may not use it. Positions can be held into the chaotic final phase, increasing variance and tail risk.
5. **Single signal score** (strength + confidence)/2 does not distinguish “strong but noisy” from “strong and stable,” which can lead to early ENTER on fragile signals.

**Improvements (performance-focused)**
1. **Calibrate category windows from historical OHLCV:** Use resolved markets and OHLCV to estimate, per category, when price typically starts moving toward resolution and when volatility peaks. Update TimeDecayAnalyzer.category_windows (or config overrides) from these estimates. Expected: better ENTER/WAIT timing and higher capital efficiency.
2. **Wire recommended exit into execution:** Pass recommend_exit_time into the execution layer (limit/TP or scheduled exit). At minimum, log and alert when a position is open past recommended exit. Expected: lock in edge, reduce tail losses.
3. **Recheck WAIT at recommended_time (or next cycle):** Ensure the trade planner or scheduler re-evaluates markets that received WAIT when the current time reaches (or passes) recommended_time, so WAIT does not become a permanent skip. Expected: fewer missed good trades.
4. **Horizon-based size discount:** Use calculate_position_horizon; pass a horizon discount to Kelly/sizing so size is reduced when expected hold is long. Expected: better return per dollar-day at risk.
5. **Use OHLCV trend, not just volatility:** Already partially done (high vol raises bar). Add: when price is already moving strongly toward 0/1, tighten the entry window (enter later) to avoid overpaying. Expected: fewer bad entries, better entry levels.

---

### Expert 2 — Justin Wolfers (UPenn / Brookings)

**Strengths**
1. **Evidence-based category structure:** Sports vs politics vs crypto mirrors empirical work on prediction markets: different event types have different convergence dynamics. The structure is testable.
2. **Validation metrics in the spec** (capital efficiency, win rate, Sharpe) are the right ones for judging whether timing adds value. That encourages measurement rather than faith in the model.
3. **Configurable thresholds** enable A/B testing and backtest-driven tuning. With 190k+ OHLCV bars, you can estimate optimal weak_signal_threshold, near_expiry_hours, etc. by category.
4. **OHLCV volatility already used:** _recent_volatility raising the ENTER bar when vol is high and time short is a simple, empirical adjustment that should reduce noisy late entries.
5. **Strong-signal early ENTER** is a reasonable empirical compromise: when signal is very high, the cost of waiting (missing the move) likely exceeds the cost of early entry; the 0.85 cutoff is tunable.

**Weaknesses / risks**
1. **Windows are not estimated from data:** The strategy spec says “historical data available” and “optimize entry timing based on historical patterns,” but category_windows are hardcoded. So the strategy is not yet evidence-based in the way the spec implies; performance will be capped until windows are calibrated.
2. **No backtest comparison in the doc:** We do not see a before/after comparison (with vs without EntryTimingOptimizer) on Sharpe, win rate, or capital efficiency. Without that, we cannot confirm the timing layer improves performance.
3. **Acceleration phase threshold** (e.g. 2h for sports) is fixed. In practice, acceleration may depend on liquidity and event type; a single threshold can misclassify and cause late ENTER or early exit.
4. **Signal strength vs. timing:** The strategy combines “signal from TimeDecayStrategy” (trend + proximity) with “timing from EntryTimingOptimizer.” If the signal is weak when we are in the optimal window, we SKIP; but we do not know from the doc whether “optimal window” is empirically optimal or assumed. Mismatch would hurt.
5. **No category-level performance reporting:** If politics underperform and sports outperform, the system does not appear to adapt. Reporting (and eventually tuning) by category would improve performance.

**Improvements (performance-focused)**
1. **Calibrate category windows from OHLCV:** For each category, use resolved markets and OHLCV to estimate when price typically starts converging and when volatility peaks. Replace or override TimeDecayAnalyzer.category_windows with these estimates. Expected: better timing, higher Sharpe.
2. **Run and publish a comparison backtest:** Backtest with use_entry_timing_optimizer=True vs False (same strategies, dates, capital). Report delta in total return, Sharpe, max drawdown, trade count, win rate. Use this to justify the layer and to tune thresholds. Expected: evidence that the timing layer helps and guidance for tuning.
3. **Wire recommended exit:** Ensure recommend_exit_time is used by execution (or at least monitored). Expected: fewer tail losses, more consistent realization of edge.
4. **Horizon-based size discount:** Reduce position size when expected hold is long (e.g. from calculate_position_horizon). Expected: better capital efficiency.
5. **Category-level diagnostics:** Log or report performance (e.g. PnL, win rate) by category. Use this to adjust category windows or thresholds by category. Expected: better allocation of risk across market types.

---

### Expert 3 — Eric Zitzewitz (Dartmouth)

**Strengths**
1. **Clear ENTER/WAIT/SKIP logic** reduces unnecessary order flow and avoids trading when timing or signal is poor. That should improve execution quality and reduce market impact.
2. **Liquidity already affects convergence rate** in TimeDecayAnalyzer (high liquidity → faster convergence). That aligns with market structure: more liquid markets incorporate information faster.
3. **Strong-signal early ENTER** and **configurable thresholds** allow the system to capture high-conviction trades without waiting for the nominal window, and to adapt to different liquidity and volatility regimes.
4. **OHLCV volatility** in the optimizer (_recent_volatility, high vol → higher bar for ENTER) is a low-cost way to avoid entering in chaotic, high-impact periods.
5. **recommend_exit_time** and **calculate_position_horizon** support capital planning and execution discipline (exit before acceleration). If wired through, they improve capital turnover and risk control.

**Weaknesses / risks**
1. **Recommended exit not wired:** recommend_exit_time is computed but may not be used by execution. Positions can be held into the final volatile phase, increasing variance and potentially worsening fills. That directly hurts performance.
2. **WAIT with no guaranteed recheck:** When the optimizer returns WAIT, the planner skips and logs. There is no explicit re-evaluation at recommended_time, so many WAITs become permanent skips and good opportunities are lost.
3. **Crowding:** If many traders use similar windows (e.g. “enter 2–4h before event”), liquidity and spreads may worsen at those times. The doc mentions anti-crowding (e.g. random offset) as a possible improvement but it is not implemented; fills could be worse than expected.
4. **No horizon-based sizing:** When entering early (long expected hold), position size is not reduced. Capital is tied up longer without compensation in the sizing; opportunity cost and capital efficiency suffer.
5. **Category windows fixed:** Static windows (sports 4h–1h, etc.) may not match actual liquidity and convergence in Polymarket. Wrong windows mean wrong ENTER/WAIT/SKIP and suboptimal use of capital.

**Improvements (performance-focused)**
1. **Wire recommend_exit_time into execution:** Pass target exit time to the execution layer (e.g. for limit/TP or scheduled exit). At minimum, log and alert when a position is open past recommended exit. Expected: lock in edge, reduce tail risk and bad exits.
2. **Recheck WAIT at recommended_time:** Ensure markets that received WAIT are re-evaluated when the clock reaches (or passes) recommended_time, so the system does not permanently skip good trades. Expected: more completed trades, higher utilization of signals.
3. **Horizon-based size discount:** Use expected hold time (e.g. from calculate_position_horizon) to scale down size when entering early. Expected: better capital efficiency and return per dollar-day.
4. **Calibrate windows from data:** Estimate category-specific entry windows from historical OHLCV (when price moves, when vol peaks). Update or override category_windows. Expected: better timing and fewer wasted WAITs.
5. **Anti-crowding (optional):** Add a small random offset to effective entry time or stagger orders (e.g. by market_id) when entering in the “optimal window,” to avoid clustering with other bots. Expected: better fills, less impact.

---

## Phase 2: Joint synthesis

**Agreement**
- All three experts agree that **calibrating category windows from historical OHLCV** would materially improve performance; current static windows are a major weakness.
- All agree that **recommend_exit_time must be wired into execution** (or at least monitored); otherwise the strategy holds risk into the chaotic final phase and loses edge.
- All agree that **WAIT with no guaranteed recheck** is a design flaw: many WAITs become permanent skips and good trades are lost.
- All agree that a **horizon-based size discount** (smaller size when expected hold is long) would improve capital efficiency.
- All support **configurable thresholds** and **strong-signal early ENTER** as already-implemented improvements; no rollback.

**Disagreement / resolution**
- Hanson emphasized information-flow/event timing; Wolfers and Zitzewitz prioritized data-driven window calibration first. **Resolution:** Calibrate windows from OHLCV first; add event-aware timing later if data and payoff justify it.
- Zitzewitz emphasized anti-crowding; Hanson and Wolfers saw it as secondary. **Resolution:** Include anti-crowding as a lower-priority improvement (better fills) after higher-impact items.

**Agreed findings (prioritized)**
1. **Critical:** Recommended exit is not enforced — positions can be held past optimal exit; increases variance and tail risk.
2. **Critical:** Category windows are static and not calibrated to data — ENTER/WAIT timing is suboptimal; calibrate from OHLCV.
3. **High:** WAIT does not recheck — many WAITs become permanent skips; good trades lost.
4. **High:** No horizon-based size discount — capital tied up too long without sizing down; hurts capital efficiency.
5. **High:** No backtest evidence that the timing layer improves performance — run comparison backtest (with vs without optimizer) and tune from results.
6. **Medium:** Category-level performance reporting — enables tuning by market type.
7. **Medium:** Anti-crowding (e.g. small random offset or stagger) — better fills when many bots use similar windows.

**Summary**
The panel concludes that Agent 08’s design (category-specific windows, ENTER/WAIT/SKIP, strong-signal early ENTER, configurable thresholds, OHLCV volatility) is sound and performance-oriented, but several implementation and calibration gaps limit results. The highest-impact fixes are: (1) wire recommended exit into execution so positions are closed before the chaotic final phase; (2) calibrate category windows from historical OHLCV so timing matches reality; (3) ensure WAIT leads to recheck at recommended_time so good trades are not permanently skipped; (4) add a horizon-based size discount so early entries use less capital. Running a comparison backtest (with vs without the timing optimizer) will quantify the benefit and guide threshold tuning. The panel explicitly did not recommend adding theoretical sophistication without a clear performance payoff.

---

## Phase 3: Audit report (filled)

### Executive summary

Agent 08’s time-decay strategy (category-specific windows, ENTER/WAIT/SKIP, strong-signal early ENTER, OHLCV volatility) is well aligned with prediction-market convergence and performance goals. The panel’s top priorities for performance improvement are: **enforcing recommended exit** so positions are not held into the final volatile phase, **calibrating category windows from historical OHLCV** so timing is evidence-based, and **rechecking WAIT at recommended_time** so good trades are not permanently skipped. A **horizon-based size discount** and a **comparison backtest** (with vs without the timing optimizer) round out the recommended actions.

---

### Critical issues

| # | Description | Impact on performance | Component |
|---|-------------|------------------------|-----------|
| 1 | Recommended exit time is computed but not enforced by execution; positions can be held into the chaotic final phase. | Higher variance, tail losses, edge given back. | EntryTimingOptimizer.recommend_exit_time; execution layer |
| 2 | Category windows (sports 4h–1h, politics 7d–1d, etc.) are static and not calibrated to actual Polymarket/OHLCV data. | ENTER/WAIT timing suboptimal; missed trades or bad entries. | TimeDecayAnalyzer.category_windows |

---

### Weaknesses

| # | Description | Risk | Component |
|---|-------------|------|-----------|
| 1 | WAIT returns recommended_time but there is no guaranteed re-evaluation at that time; WAIT often becomes a permanent skip. | Good trades lost; lower utilization of signals. | TradePlanner + EntryTimingOptimizer |
| 2 | No horizon-based size discount; early entries use full size despite long expected hold. | Capital tied up; lower return per dollar-day. | Kelly/sizing + calculate_position_horizon |
| 3 | No published comparison backtest (with vs without EntryTimingOptimizer). | Cannot confirm timing layer improves Sharpe/returns or tune thresholds empirically. | Backtest + documentation |
| 4 | Single composite signal score (strength + confidence)/2; does not distinguish fragile vs stable strong signals. | Some early ENTERs on noisy signals. | EntryTimingOptimizer.should_enter_now |

---

### Areas for improvement

| # | Improvement | Expected benefit | Priority |
|----|-------------|------------------|----------|
| 1 | Wire recommend_exit_time into execution (or monitor and alert when position open past it). | Lock in edge; reduce tail losses and variance. | H |
| 2 | Calibrate category windows from historical OHLCV (per category: when price moves, when vol peaks). | Better ENTER/WAIT timing; higher Sharpe and capital efficiency. | H |
| 3 | Recheck WAIT at recommended_time (scheduler or next cycle re-evaluates market). | Fewer missed good trades; better signal utilization. | H |
| 4 | Horizon-based size discount (e.g. effective_fraction = base * min(1, target_hold / actual_hold)). | Better capital efficiency; higher return per dollar-day. | H |
| 5 | Run comparison backtest (use_entry_timing_optimizer True vs False); report delta (Sharpe, return, trades, win rate); tune thresholds from results. | Evidence that timing helps; data-driven tuning. | H |
| 6 | Category-level performance reporting (PnL, win rate by category). | Tune windows/thresholds by market type. | M |
| 7 | Anti-crowding: small random offset or stagger when entering in optimal window. | Better fills; less impact. | M |

---

### Prioritized recommendations

1. **Wire recommend_exit_time into execution.** Pass the recommended exit time to the execution layer so positions are closed (or at least monitored) before the acceleration phase. **Rationale:** Directly reduces tail risk and variance; locks in the edge the strategy is designed to capture.

2. **Calibrate category windows from OHLCV.** For each category, use resolved markets and OHLCV to estimate when price typically starts moving toward resolution and when volatility peaks. Update TimeDecayAnalyzer.category_windows (or config overrides) from these estimates. **Rationale:** Static windows are a critical weakness; data-driven windows should improve ENTER/WAIT timing and Sharpe.

3. **Recheck WAIT at recommended_time.** Ensure that when EntryTimingOptimizer returns WAIT with recommended_time, the same market is re-evaluated when the clock reaches (or passes) that time (e.g. via scheduler or next planning cycle). **Rationale:** Prevents WAIT from becoming a permanent skip and recovers good trades.

4. **Add horizon-based size discount.** Use calculate_position_horizon (or equivalent) to compute expected hold time; pass a horizon discount to Kelly/sizing so that effective_fraction is reduced when expected hold is long. **Rationale:** Improves capital efficiency and return per dollar-day at risk.

5. **Run comparison backtest and document.** Backtest with use_entry_timing_optimizer=True vs False (same strategies, dates, capital). Report delta in total return, Sharpe, max drawdown, trade count, win rate. Use results to tune thresholds and to justify the timing layer. **Rationale:** Provides evidence of performance impact and a basis for threshold tuning.

6. **Add category-level performance reporting.** Log or report PnL and win rate by category (sports, politics, crypto, etc.). **Rationale:** Enables tuning of windows and thresholds by market type.

7. **Consider anti-crowding.** When entering in the optimal window, add a small random offset to effective entry time or stagger orders (e.g. by market_id). **Rationale:** May improve fills and reduce impact when many bots use similar windows.

---

### Out of scope

The panel **did not** recommend:
- Adding theoretical sophistication or more complex convergence models without evidence of performance payoff.
- New features that only improve “elegance” or interpretability without a clear link to returns, Sharpe, or capital efficiency.
- Expanding the number of categories or model complexity before calibrating existing category windows from data.
