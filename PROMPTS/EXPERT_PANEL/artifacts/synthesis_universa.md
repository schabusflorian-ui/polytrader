# Joint Synthesis: Universa Tail Risk Expert Panel

**Panel:** Nassim Taleb, Mark Spitznagel, Investment Manager at Universa  
**Input:** Three independent memos (review_taleb.md, review_spitznagel.md, review_universa_im.md) plus strategy spec, handover, data requirements, implementation summaries.

---

## (a) Agreement

- **Payoff structure is genuinely optionality.** All three experts agree the strategy has real convexity: limited downside (premium), large upside if the tail hits. Taleb: "real optionality"; Spitznagel: "left-tail protection, right-tail exposure respected"; IM: "clear, auditable rule."
- **Ex-ante only is correct.** No resolution or future data in the signal; filters are liquidity, volume, time-to-close, optional vol regime. All agree this is right for backtest/live alignment and bias avoidance.
- **Risk controls match tail profile.** −25% stop, +100% take-profit, 60-day time exit, no trailing. All agree this is appropriate for tail optionality.
- **Fixed 60-day time exit is a weakness.** All three raised it: it ignores time-to-resolution; we may exit before resolution or hold decayed optionality too long. Resolution-aware exit (e.g. min(60 days, days_to_resolution - 1)) would improve PnL and capital efficiency.
- **Position/sizing caps for tail strategy.** Spitznagel and Universa IM both want confirmation or implementation of tail-specific caps (e.g. max % of capital or max N positions in tail_risk_optionality) so we do not over-allocate to tail bets. Taleb's barbell suggestion is consistent (cap tail leg).
- **Volatility regime as default or backtest.** Spitznagel and Universa IM recommend backtesting with `require_high_vol_regime=True` and considering it as default or a conservative preset; Taleb noted vol regime as optional reduces model dependency. Panel agrees: test it; if it improves Sharpe, use it.
- **Strength formula and sizing.** Taleb and Spitznagel both flagged that signal strength is ad hoc and sizing is downstream; IM wants caps. Panel agrees: document or calibrate strength; ensure risk layer applies tail-specific sizing/caps.

---

## (b) Disagreement and resolution

- **"Cheap lottery" vs "mispriced optionality."** Taleb emphasized the strategy may buy fairly priced tail outcomes (negative EV); Spitznagel focused on payoff structure and cost of carry. **Resolution:** Both are right. The strategy does not explicitly filter for "edge." Panel agrees: add a simple ex-ante edge filter (e.g. vol regime, or historical price percentile if available) to reduce fair-lottery tickets; backtest "mispriced" vs "fair" subsample to guide the filter.
- **Barbell in portfolio.** Taleb suggested barbell allocation (cap tail, rest in core); Spitznagel noted the implementation is tail-only, not a classical "hedge of a core." **Resolution:** For this agent, tail-only is acceptable as "tail optionality." At portfolio level, cap tail allocation (e.g. 5–10%) to implement a barbell; do not require the strategy class to hold a core.
- **Naming: tail hedging vs tail optionality.** Spitznagel distinguished "tail hedging" (hedge of a core) from "tail optionality" (standalone tail bets). **Resolution:** Use "tail optionality" for this strategy; keep "tail hedging" for a future design that explicitly references a core book.

---

## (c) Agreed findings (prioritized)

1. **Wire time-based exit to resolution.** Set time exit to min(60 days, days_until_resolution - 1) using market.end_date. **Impact:** Better payoff capture, less holding decayed optionality. **Component:** get_risk_controls_for_signal() in tail_risk_strategy.py.
2. **Confirm or implement tail-specific position/sizing caps.** Ensure risk or execution layer caps capital or number of positions for tail_risk_optionality (e.g. 5–10% of equity, or max N positions). **Impact:** Prevents over-concentration and blow-up on a string of decay. **Component:** risk layer / agent allocation.
3. **Backtest with require_high_vol_regime=True; consider default or preset.** Compare Sharpe and drawdown vs current default. If improved, make it default or add a "conservative" preset. **Impact:** Concentrate tail bets when vol is elevated, when mispricing is more likely. **Component:** auto_register default_config; backtest.
4. **Add a simple ex-ante edge filter.** Reduce fair-lottery tickets: e.g. require elevated realized vol, or (if data allows) tail price below historical percentile. Backtest "mispriced" vs "fair" subsample first. **Impact:** Improve expected value of tail book. **Component:** TailRiskOptionalityStrategy.analyze() filters.
5. **Document or calibrate signal strength.** Tie strength to something interpretable (e.g. vol regime percentile) or make it configurable and backtest; ensure sizing layer does not over-bet on arbitrary strength. **Impact:** More predictable sizing and risk. **Component:** tail_risk_strategy.py strength calculation; risk layer.
6. **Run walk-forward and bias script before deploy; add to process.** Enforce overfitting_score < 1.5 and bias_detection.is_valid() before paper/live. **Impact:** Operational reliability and competition compliance. **Component:** Process/CI/checklist.
7. **Monitor concentration (category, horizon) in live/paper.** Track concentration of tail positions; add soft limits or alerts if one bucket dominates. **Impact:** Avoid unintended concentration. **Component:** Monitoring/risk layer.

---

## (d) Summary

The panel concludes that the Universa Tail Risk strategy (tail_risk_optionality) is **sound in design**: real optionality, ex-ante only, risk controls appropriate for tail. The main gaps are **operational and calibration**: (1) time exit is fixed at 60 days instead of resolution-aware, which hurts payoff capture and capital efficiency; (2) tail-specific position/sizing caps are not clearly confirmed in the stack, which could lead to over-allocation; (3) volatility regime is off by default, so tail bets may be spread across calm and stressed regimes instead of concentrated when optionality is more likely mispriced. Top priorities for performance improvement: **wire time exit to resolution**, **confirm or add tail position/capital caps**, and **backtest and consider defaulting to high-vol regime**. The panel did not recommend adding theoretical sophistication (e.g. implied vol, fear index) without evidence of performance payoff; improvements should stay ex-ante and implementable with current or easily extended data.
