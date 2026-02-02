# Audit Report: Universa Tail Risk Strategy (Agent 08)

**Panel:** Nassim Taleb, Mark Spitznagel, Investment Manager at Universa  
**Process:** Independent review (Phase 1) → Joint synthesis (Phase 2) → This report (Phase 3).  
**Scope:** Performance-focused; no sophistication-only recommendations.  
**Sources:** `review_taleb.md`, `review_spitznagel.md`, `review_universa_im.md`, `synthesis_universa.md` (PROMPTS/EXPERT_PANEL/artifacts/).

---

## 1. Executive summary

The panel concludes that the Universa Tail Risk strategy (tail_risk_optionality) is **sound in design**: real optionality (convex payoff), ex-ante only, risk controls appropriate for tail. The main gaps are **operational and calibration**: (1) time exit is fixed at 60 days instead of resolution-aware, which hurts payoff capture and capital efficiency; (2) tail-specific position/sizing caps are not clearly confirmed in the stack, which could lead to over-allocation; (3) volatility regime is off by default, so tail bets may be spread across calm and stressed regimes instead of concentrated when optionality is more likely mispriced. **Top priorities:** wire time exit to resolution, confirm or add tail position/capital caps, and backtest and consider defaulting to high-vol regime. The panel did not recommend adding theoretical sophistication (e.g. implied vol, fear index) without evidence of performance payoff.

---

## 2. Critical issues

| # | Description | Impact on performance | Component |
|---|-------------|------------------------|-----------|
| 1 | Fixed 60-day time exit for all positions | Exits before resolution (losing the option) or holds decayed optionality too long; capital inefficiency | `get_risk_controls_for_signal()` in `tail_risk_strategy.py` |
| 2 | No confirmed tail-specific position/sizing caps | Risk of over-allocating to tail bets; blow-up on string of decay | Risk layer / agent allocation / execution |
| 3 | Signal strength formula is ad hoc | Sizing downstream is arbitrary; over- or under-bet | `TailRiskOptionalityStrategy.analyze()` strength calculation; risk layer |

---

## 3. Weaknesses

| # | Description | Risk | Component |
|---|-------------|------|-----------|
| 1 | No distinction between "fair lottery" and "mispriced optionality" | Buying fairly priced tails (negative EV after fees) | Strategy filters; no ex-ante edge filter |
| 2 | Volatility regime off by default | Tail bets in calm regimes where optionality often fairly priced; under-concentration in stress | `auto_register.py` default_config; strategy constructor |
| 3 | No explicit cost-of-carry or premium budget | Portfolio-level decay and aggregate premium not tracked | Agent / risk layer |
| 4 | Backtest vs live: execution and liquidity | Illiquid tail outcomes can have wide spreads; fill and slippage risk | Min liquidity/volume filters; monitoring in live |
| 5 | Single strategy, no diversification across tail "types" | Concentration in one category or horizon | Monitoring; optional soft limits by category/horizon |

---

## 4. Areas for improvement

| # | Improvement | Expected benefit | Priority |
|----|-------------|------------------|----------|
| 1 | Wire time-based exit to resolution (min(60d, days_to_resolution - 1)) | Better payoff capture, less holding decayed optionality | H |
| 2 | Confirm or implement tail-specific position/capital caps (e.g. 5–10% of equity, max N positions) | Prevents over-concentration and blow-up | H |
| 3 | Backtest with require_high_vol_regime=True; consider default or conservative preset | Concentrate tail bets when vol elevated, when mispricing more likely | H |
| 4 | Add simple ex-ante edge filter (e.g. elevated realized vol, or historical price percentile if available) | Reduce fair-lottery tickets; improve expected value | M |
| 5 | Document or calibrate signal strength; tie to vol regime or make configurable | More predictable sizing and risk | M |
| 6 | Run walk-forward and bias script before deploy; add to process/CI | Operational reliability and competition compliance | M |
| 7 | Monitor concentration (category, horizon) in live/paper; soft limits or alerts | Avoid unintended concentration | L |

---

## 5. Prioritized recommendations

1. **Action:** Wire time-based exit to resolution in `get_risk_controls_for_signal()`: set `time_based_exit_at` to min(now + 60 days, resolution_date - 1 day) using `market.end_date`. **Rationale:** Improves payoff capture and capital efficiency; all three experts raised this.

2. **Action:** Confirm or implement tail-specific position/sizing caps (e.g. max 5–10% of equity in tail_risk_optionality, or max N open tail positions) in the risk layer or agent allocation. **Rationale:** Prevents over-allocation; Spitznagel and Universa IM both required it.

3. **Action:** Backtest with `require_high_vol_regime=True`; compare Sharpe and drawdown vs current default. If improved, make it default or add a "conservative" preset in `auto_register.py`. **Rationale:** Concentrate tail bets when optionality is more likely mispriced.

4. **Action:** Add a simple ex-ante edge filter (e.g. require elevated realized vol, or tail price below historical percentile if data allows); backtest "mispriced" vs "fair" subsample first. **Rationale:** Reduce fair-lottery tickets; Taleb and panel agreed.

5. **Action:** Document or calibrate signal strength (tie to vol regime percentile or make configurable); ensure risk layer does not over-bet on arbitrary strength. **Rationale:** More predictable sizing; Taleb and Spitznagel flagged it.

6. **Action:** Enforce run of `run_universa_tail_risk_walk_forward.py` (overfitting_score < 1.5, bias_detection.is_valid()) before paper/live; add to checklist or CI. **Rationale:** Operational reliability and competition compliance.

7. **Action:** Add monitoring for concentration of tail positions by category and time-to-resolution in live/paper; soft limits or alerts if one bucket dominates. **Rationale:** Avoid unintended concentration; Universa IM.

---

## 6. Out of scope

- Adding theoretical sophistication (e.g. implied vol, fear index, extreme-events DB) without evidence of performance payoff.
- Requiring the strategy class to hold a "core" book; tail-only is acceptable; barbell implemented at portfolio level via caps.
- Complexity for its own sake; all improvements should stay ex-ante and implementable with current or easily extended data.
