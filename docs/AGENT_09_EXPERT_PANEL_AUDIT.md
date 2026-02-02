# Agent 09: Expert Panel Audit Report

**Scope:** Systematic Portfolio Agent (Agent 09) — strategies, design, and implementation.  
**Panel:** Ed Thorp (Kelly/sizing), Ray Dalio (risk parity), Cliff Asness (systematic/regime).  
**Goal:** Performance improvement; not sophistication or novelty.

**Artifacts reviewed:** [AGENT_09_systematic_portfolio.md](../PROMPTS/AGENTS/AGENT_09_systematic_portfolio.md), [AGENT_09_IMPLEMENTATION_NOTES.md](AGENT_09_IMPLEMENTATION_NOTES.md), [AGENT_09_DATA_REQUIREMENTS.md](AGENT_09_DATA_REQUIREMENTS.md), and strategy code: `systematic_risk_parity_strategy.py`, `regime_adaptive_systematic_strategy.py`, `thorp_quantitative_strategy.py`.

---

## Part 1: Independent Reviews

### 1.1 Ed Thorp — Kelly Criterion, Edge Estimation, Position Sizing

**Lens:** Optimal bet sizing from estimated edge and variance; fractional Kelly; no overbetting.

**Findings**

- **Edge proxy:** All three strategies use return/volatility (ex-ante) as a proxy for edge. That is bias-safe and reasonable. True Kelly needs win probability and payoff distribution; here the “edge” is a Sharpe-like ratio. **Performance impact:** In prediction markets, payoff is binary (e.g. 0 or 1); the proxy ignores that. Strength may be mis-calibrated when payoff shape differs from a symmetric return distribution.
- **Fractional Kelly:** Thorp strategy uses `kelly_fraction=0.25` and caps strength via `max_strength=0.5` and `max_edge_for_cap=0.15`. The formula `strength = (edge_capped / max_edge_for_cap) * kelly_fraction * max_strength` scales with edge and fraction. **Good:** Conservative cap. **Weakness:** No explicit link to actual win probability or odds; the “fraction” is a scaling knob, not derived from uncertainty in edge estimate. **Performance impact:** In high-edge regimes you may underbet (cap at 0.5–0.6); in low-edge you may still bet when true edge is negative if vol is understated.
- **Risk parity and regime strategies:** Strength is set by ex-ante Sharpe (capped at 2.0) and high-edge uncap (0.95 when |Sharpe| ≥ 1.0 and vol low). **Good:** Reduces size in noisy regimes. **Weakness:** Sharpe is return/vol over one window; it is not a direct edge-for-Kelly. **Performance impact:** Same as above — possible mis-calibration vs true binary payoff.
- **Context:** Skip when `available_capital/equity < min_capital_pct` or `positions >= max_positions_for_signal` avoids tiny or over-diversified bets. **Good** for capital efficiency.
- **Risk controls:** -10% stop, +40% take-profit, 8% trailing. Asymmetric targets are in the right direction for letting winners run. **Performance impact:** Fixed -10% may be tight for high-vol markets; consider volatility-scaled stop or evidence-based tuning.

**Summary (Thorp):** Edge proxy is usable and conservative. Main performance risks: (1) strength not tied to actual win probability/odds, (2) caps may underbet in the best opportunities, (3) no explicit treatment of estimation error in edge.

---

### 1.2 Ray Dalio — Risk Parity, Risk Contribution, Diversification

**Lens:** Equal risk contribution across the portfolio; diversification; consistent risk management.

**Findings**

- **“Risk parity” in name only:** The strategy is single-market. Signal strength scales with inverse volatility (risk-parity-style *within* the signal), but there is **no cross-market risk parity**. Each market is sized in isolation. The design doc (Option A) explicitly defers portfolio-level risk parity to a future layer. **Performance impact:** The book can be concentrated in a few high-conviction names; drawdowns can be larger than under true risk parity. Correlation is ignored, so correlated positions add more risk than the system assumes.
- **No correlation:** Data requirements state that correlation is not used; it could be added later from OHLCV in a portfolio layer. **Performance impact:** In stress, correlated positions will move together; diversification is overstated.
- **Risk controls:** Same -10% / +40% / 8% trailing across all strategies and markets. **Good:** Consistency. **Weakness:** No adjustment for market-specific volatility or liquidity. **Performance impact:** High-vol markets may hit -10% often; low-vol may rarely reach +40%; PnL profile could be suboptimal per market type.
- **Context:** `max_positions_for_signal` limits how many positions can be opened but does not rebalance or equalize risk across existing positions. **Performance impact:** No mechanism to trim oversized or add to underweight positions from a risk-parity perspective.
- **Strengths:** Defensive handling (no signal when data missing), ex-ante only, outcome ID from `all_outcomes[0].id`. These support robustness and operational correctness, not directly performance.

**Summary (Dalio):** The approach is “risk-parity-inspired” single-market signals, not portfolio risk parity. Largest performance gap: no equalization of risk contribution across positions and no correlation awareness. Second: one-size-fits-all stops/targets.

---

### 1.3 Cliff Asness — Systematic Quant, Regime, Volatility Targeting

**Lens:** Clear factors, regime robustness, volatility targeting, systematic implementation.

**Findings**

- **Regime definition:** Regime-adaptive strategy uses (1) high-vol (vol ≥ 5%) → scale down by 0.6, (2) trend strength = |ret_medium|/vol; if below 0.5, “range” regime → skip (skip_range_regime=True) or scale by 0.75. **Good:** Simple, ex-ante, no look-ahead. **Weakness:** Regime is volatility + trend strength only; no macro, liquidity, or cross-asset regime. **Performance impact:** In “trend” that is actually mean-reverting, or “range” that breaks out, the regime rule can be wrong; robustness across regimes is untested without walk-forward.
- **Skip vs scale in range:** Default is skip (no signal in range). **Good:** Avoids whipsaw. **Performance impact:** Some range regimes have exploitable mean reversion; skipping may leave money on the table. Depends on data; should be validated.
- **Volatility targeting:** Strength scales with inverse vol (risk parity) and is reduced in high vol. There is no explicit “target vol” or portfolio vol target. **Performance impact:** Book vol is whatever emerges from signals; in high-vol periods size drops, which is a form of vol targeting, but not explicit.
- **Factor clarity:** The “factor” is momentum (short/medium return) with strength from ex-ante Sharpe or edge proxy. Clear and implementable. **Weakness:** Single factor; no value, carry, or other diversifying signals. **Performance impact:** All strategies are momentum-driven; in prolonged momentum drawdowns, the whole agent suffers.
- **Data:** OHLCV-only, single-market. Sufficient for the current design. **Performance impact:** No use of order flow, volume profile, or cross-market data limits the opportunity set and potential diversification.
- **High-edge uncap:** When |Sharpe| ≥ 1.0 and vol low (risk parity/regime), or when edge proxy high and vol low (Thorp), strength cap is raised. **Good:** Allows larger size in the best setups. **Performance impact:** Positive if the edge proxy is reliable; negative if it overstates edge (e.g. short windows, thin data).

**Summary (Asness):** Design is systematic and bias-safe. Main performance risks: (1) regime definition is narrow and may misclassify, (2) single momentum factor, (3) no explicit vol target, (4) high-edge uncap depends on quality of edge proxy.

---

## Part 2: Joint Review

**Synthesis**

- All three agree: the system is **bias-safe and ex-ante**; outcome ID and defensive handling are correct. No look-ahead.
- All three agree: **no true portfolio risk parity** — no equal risk contribution across positions, no correlation. This is the largest structural gap for a “systematic portfolio” agent.
- All three agree: **edge/strength is a proxy** (return/vol or Sharpe), not tied to actual win probability or binary payoff. Calibration is heuristic; could underbet or overbet depending on regime and data.
- Thorp and Asness: **high-edge uncap** is a good idea but depends on edge proxy quality; should be validated (e.g. walk-forward, out-of-sample).
- Dalio and Asness: **one-size-fits-all risk controls** (-10% / +40%) are a simplification; volatility- or liquidity-adjusted bands could improve performance.

**Tensions**

- **Thorp:** Prefers conservative sizing and fractional Kelly; caps are acceptable. **Asness:** Would consider raising caps in clearly high-edge regimes if evidence supports it. **Resolution:** Keep caps; tune with data (e.g. backtest and walk-forward) rather than raising by default.
- **Dalio:** Wants portfolio-level risk parity and correlation. **Asness:** Accepts Option A for now but agrees a portfolio layer is the right next step. **Resolution:** Document as top improvement; implement when a portfolio layer exists.

**Priorities (agreed, by performance impact)**

1. Add or design a **portfolio layer** that equalizes risk contribution across positions (and uses correlation if available).
2. **Validate and tune** edge proxy and strength caps (walk-forward, out-of-sample); consider payoff-aware sizing if data allows.
3. **Regime robustness:** Test regime logic across different market environments; consider relaxing “skip range” in data where range is exploitable.
4. **Risk controls:** Explore volatility- or liquidity-adjusted stop/target (without look-ahead).

---

## Part 3: Audit Report

### 3.1 Executive Summary

The Agent 09 strategies are **systematically implemented, ex-ante, and bias-safe**. The main performance limit is that **portfolio construction is not risk parity** — signals are per-market with risk-parity-style strength, but there is no cross-market risk equalization or correlation. Edge is approximated by return/volatility; strength caps are conservative. To improve performance: (1) add a portfolio layer for risk parity and, if possible, correlation; (2) validate and tune edge proxy and caps with walk-forward; (3) stress-test regime logic and consider volatility-aware risk controls.

### 3.2 Issues (Concrete Problems)

| # | Issue | Location / Strategy | Performance impact |
|---|--------|---------------------|--------------------|
| 1 | No portfolio-level risk parity; each market sized in isolation | Design (Option A); all | Concentration and correlated drawdowns; diversification overstated. |
| 2 | Correlation not used | Data requirements; portfolio layer absent | Risk in stress understated. |
| 3 | Edge proxy (return/vol) not tied to binary payoff or win probability | All three strategies | Strength may be mis-calibrated; underbet or overbet in some regimes. |
| 4 | Fixed stop -10% and target +40% for all markets | `get_risk_controls_for_signal` | High-vol markets may stop out often; low-vol may rarely hit target. |
| 5 | Regime = vol + trend strength only; no macro/liquidity | Regime-adaptive | Wrong regime in some environments; possible missed or wrong signals. |
| 6 | Single factor (momentum); no diversifying factors | All strategies | All strategies hurt together in momentum drawdowns. |
| 7 | High-edge uncap (0.95 / 0.6) depends on quality of ex-ante Sharpe/edge | Risk parity, regime, Thorp | If proxy overstates edge, overbetting in “high edge” regimes. |

### 3.3 Weaknesses (Structural / Design Gaps)

- **Portfolio layer absent:** No rebalancing, no risk contribution equalization, no correlation in position sizing. Documented as future work; remains the largest gap.
- **Regime definition narrow:** Only volatility and trend strength; no cross-asset or liquidity regime. Robustness across regimes not yet validated with walk-forward.
- **Single outcome per market:** Strategies use `all_outcomes[0]`; no explicit handling of multi-outcome or multi-leg markets. Limits scope to single-outcome markets.
- **No explicit volatility target:** Size responds to vol (inverse vol, high-vol scale-down) but there is no target portfolio volatility. Vol is emergent.
- **min_sharpe_for_signal and min_abs_return_for_signal:** Act as entry bars; default min_sharpe_for_signal=0 so only return threshold applies. If set high, may filter out good opportunities; if low, may add noise. Tuning is data-dependent.

### 3.4 Areas for Improvement (Performance-Focused, Ordered by Impact)

**High impact**

1. **Portfolio layer:** Implement or specify a layer that consumes per-market signals and (a) equalizes risk contribution across positions (risk parity), (b) uses correlation if available (e.g. from rolling OHLCV), (c) enforces concentration limits. This directly addresses the “risk parity in name only” gap.
2. **Validate edge proxy and caps:** Run walk-forward and out-of-sample tests; compare realized win rate and PnL to ex-ante Sharpe/edge. Tune `max_strength`, `max_edge_for_cap`, `kelly_fraction`, and high-edge uncap thresholds so that strength is better aligned with realized edge. If possible, incorporate payoff shape (binary) into sizing.
3. **Regime robustness:** Backtest regime logic across different periods (trend, range, high vol, low vol). If “skip range” loses opportunity in some data, consider a data-driven rule (e.g. scale instead of skip when volatility is below X). Keep all filters ex-ante.

**Medium impact**

4. **Volatility- or liquidity-adjusted risk controls:** Without look-ahead, allow stop/target (or trailing distance) to scale with recent volatility or liquidity (e.g. wider stop in high vol). Requires clear ex-ante definition and testing.
5. **Entry bar tuning:** Revisit `min_abs_return_for_signal` (default 1.5%) and optional `min_sharpe_for_signal` with backtest; aim for fewer but higher-quality signals if that improves Sharpe.
6. **Correlation from OHLCV:** In portfolio layer, compute rolling return correlation across markets from OHLCV; use to diversify or limit correlated exposure. Ex-ante only.

**Lower impact**

7. **Liquidity filter:** Skip or reduce size in very low liquidity (if available in context or market data). Reduces slippage and failed execution.
8. **Time-to-resolution:** If ex-ante time-to-resolution is available, reduce size or skip when horizon is very short. Avoids resolution noise; keep filter ex-ante.

**Excluded (no clear performance rationale)**

- Adding complexity (e.g. more factors, more regimes) without evidence it improves Sharpe or drawdown.
- Changing bias/roadblock rules (e.g. using resolution outcomes or future data).

---

## References

- [AGENT_09_systematic_portfolio.md](../PROMPTS/AGENTS/AGENT_09_systematic_portfolio.md) — Prompt, risk controls, bias requirements.
- [AGENT_09_IMPLEMENTATION_NOTES.md](AGENT_09_IMPLEMENTATION_NOTES.md) — Implemented strategies, registration, limits.
- [AGENT_09_DATA_REQUIREMENTS.md](AGENT_09_DATA_REQUIREMENTS.md) — Data and Option A.
- [BIAS_PREVENTION_GUIDE.md](BIAS_PREVENTION_GUIDE.md) — Bias rules.
- [STRATEGY_RISK_CONTROL_GUIDE.md](STRATEGY_RISK_CONTROL_GUIDE.md) — Risk control implementation.
