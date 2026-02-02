# Expert Panel Audit: Strategies and Approach

**Scope:** Competition framework, backtest and sizing (Kelly, edge), representative strategies (Agent 07 Market Efficiency, Agent 08 Time Decay / Tail Risk), strategy selection and paper trading. Agent 09 already audited in [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md); this report focuses on cross-cutting issues and Agents 07/08.

**Panel:** Eugene Fama (market efficiency, empirical rigor), Andrei Shleifer (limits to arbitrage, behavioral), Ed Thorp (Kelly, edge, position sizing).

**Goal:** Performance improvement (Sharpe, drawdown, alpha, win rate, profit factor); not sophistication or novelty.

**Artifacts reviewed:** [competition.py](../src/polytrader/agents/competition.py), [engine.py](../src/polytrader/backtest/engine.py), [Kelly engine](../src/polytrader/risk/polymarket/kelly/engine.py), [enhanced_edge_calculator.py](../src/polytrader/risk/polymarket/enhanced_edge_calculator.py), [market_efficiency_strategy.py](../src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py), [market_efficiency_scorer.py](../src/polytrader/signals/polymarket/market_efficiency_scorer.py), [trade_planner.py](../src/polytrader/signals/polymarket/trade_planner.py), [COMPETITION_FRAMEWORK.md](../PROMPTS/AGENTS/COMPETITION_FRAMEWORK.md), [AGENT_07_MARKET_EFFICIENCY.md](../PROMPTS/AGENTS/AGENT_07_MARKET_EFFICIENCY.md), [AGENT_08_TIME_DECAY_STRATEGY.md](../PROMPTS/AGENTS/AGENT_08_TIME_DECAY_STRATEGY.md), [AGENT_08_universa_tail_risk.md](../PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md), [QUICK_REFERENCE_TABLE.md](../PROMPTS/AGENTS/QUICK_REFERENCE_TABLE.md).

---

## Part 1: Independent Reviews

### 1.1 Eugene Fama — Market Efficiency, Bias, Empirical Rigor

**Lens:** When are prices "wrong" vs noise? Is the efficiency score well-defined and testable? Selection bias, survivorship, look-ahead.

**Findings**

- **Competition scoring** ([competition.py](../src/polytrader/agents/competition.py)): Sharpe 40%, drawdown 20%, alpha 20%, win rate 10%, profit factor 10%. Sharpe normalized as `min(1, sharpe/3)`; drawdown as `1 - max_drawdown_pct/50`; alpha as `(alpha+0.1)/0.3` clamped. **Good:** Weights align with risk-adjusted performance. **Weakness:** Alpha normalization assumes alpha in roughly [-0.1, 0.2]; if alpha is routinely outside that range, score is capped and discriminates poorly. **Performance impact:** Tuning strategies to game these caps (e.g. targeting Sharpe just below 3) can distort true risk/return; the formula is not derived from a formal objective.
- **Overfitting and bias** ([competition.py](../src/polytrader/agents/competition.py)): Overfitting score &gt; 1.5 penalizes Sharpe; min 10 trades else 50% Sharpe penalty; bias detection can disqualify. **Good:** Encourages robustness and sufficient sample. **Weakness:** Min 10 trades is low for statistical inference; survivorship and resolution bias are checked but the backtest universe (open vs resolved markets) must be explicit. **Performance impact:** Strategies that barely clear 10 trades may be noisy; disqualification rules must be applied consistently to the same universe across agents.
- **Agent 07 efficiency score** ([market_efficiency_scorer.py](../src/polytrader/signals/polymarket/market_efficiency_scorer.py), [market_efficiency_strategy.py](../src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py)): Score 0 = inefficient, 1 = efficient; thresholds `efficient_threshold=0.7`, `bot_threshold=0.6`; strategy uses `efficiency_threshold=0.6`, `min_priority=0.55`, `min_horizons_agree=3`, stable regime (15 min, 3 runs). **Good:** Ex-ante inputs (spread, arbitrage tightness, trading patterns, price behavior); no resolution data. **Weakness:** Efficiency score is a composite of heuristics; it is not a direct test of "predictable mispricing." Without out-of-sample validation that low-efficiency markets actually yield higher risk-adjusted returns, we may be trading noise or selection. **Performance impact:** If the score does not predict alpha, we concentrate in the wrong markets; A/B/C validation (inefficient vs efficient subsets) is essential and should be mandatory before relying on the score.
- **Backtest data** ([engine.py](../src/polytrader/backtest/engine.py)): Time-step simulation; market state at current time only; no future data in signals. **Good:** No look-ahead in the loop. **Weakness:** Resolution and universe (resolved vs open only) affect survivorship; the audit did not confirm that backtest runs use a resolved/closed universe where required for bias checks. **Performance impact:** Survivorship bias inflates backtest returns and rank; must be explicitly controlled.
- **Stable regime** ([market_efficiency_strategy.py](../src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py)): Regime change confirmed over 15 min and 3 consecutive runs. **Good:** Reduces whipsaw from noisy classification. **Weakness:** 15 min is arbitrary; in fast-moving markets true regime shifts may be missed. **Performance impact:** Trade-off between false regime switches and lag; should be validated by regime.

**Summary (Fama):** Scoring and bias controls are directionally right. The main performance risk is that the **efficiency score is not empirically validated** as a predictor of alpha; without A/B/C or out-of-sample proof that "inefficient" markets outperform, we may be over-concentrating in noise. Second: ensure backtest universe and min-trade/overfitting rules are applied consistently and that alpha normalization does not hide poor discrimination.

---

### 1.2 Andrei Shleifer — Limits to Arbitrage, Persistence of Edge

**Lens:** Why would edge survive? Liquidity, horizon, risk limits. Are we overestimating tradable edge or underestimating arbitrage limits?

**Findings**

- **Efficiency-aware sizing** ([engine.py](../src/polytrader/backtest/engine.py), [kelly/engine.py](../src/polytrader/risk/polymarket/kelly/engine.py)): When an "efficiency" strategy is present, `use_efficiency_aware_sizing=True`; Kelly scales `scaled_fraction` by `priority` (0–1). Priority and regime are taken from signal metadata and passed into `BetSizingRequest`. **Good:** High-priority (inefficient) markets get larger size, low-priority smaller; aligns with "bet more where we have edge." **Weakness:** Priority is a single scalar; it does not incorporate **how long** the inefficiency is expected to persist (holding period, liquidity, arbitrageur entry). If bots or arbitrageurs close the gap quickly, we may size up into disappearing edge. **Performance impact:** Overbetting in markets where edge is short-lived increases drawdown and reduces Sharpe; consider time-to-arbitrage or opportunity-window in the sizing logic.
- **Edge reduction in efficient/bot-dominated regimes** ([enhanced_edge_calculator.py](../src/polytrader/risk/polymarket/enhanced_edge_calculator.py)): `adjust_for_regime` multiplies edge by 0.5 for efficient/bot_dominated, 0.85 for semi_efficient. **Good:** Reduces size where we assume no edge. **Weakness:** Factors are heuristic; no evidence that 0.5/0.85 match realized edge in those regimes. **Performance impact:** If we over-reduce, we leave money on the table; if we under-reduce, we overbet in bad regimes. Calibrate with regime-specific backtests or outcome data.
- **Anti-arbitrage and opportunity window** ([market_efficiency_strategy.py](../src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py)): `min_opportunity_seconds=10.0` skips when arbitrage opportunity is too short (HFT-dominated). **Good:** Avoids competing with HFT on sub-second gaps. **Weakness:** 10 seconds may still be too short for execution in some markets; no explicit liquidity or execution-cost check. **Performance impact:** We may filter out some viable opportunities or still enter others that close before we can trade; execution assumptions should be explicit.
- **Circuit breaker in backtest** ([engine.py](../src/polytrader/backtest/engine.py)): `consecutive_losses_by_market` is updated on resolution (count of consecutive losses per market). **Weakness:** The count is **tracked but not used** to scale down subsequent Kelly fraction for that market. So the "circuit breaker" does not yet reduce size after a streak of losses. **Performance impact:** Missing drawdown control; after 3+ consecutive losses on a market, we should reduce or skip size until evidence of mean reversion or regime change.
- **Liquidity and execution** ([trade_planner.py](../src/polytrader/signals/polymarket/trade_planner.py), Kelly liquidity tiers): Liquidity tier adjusts Kelly; filter tier sets size to 0. **Good:** Avoids illiquid names. **Weakness:** Slippage and fill probability are not explicitly tied to edge estimate; in prediction markets, thin orderbooks can make quoted "edge" unrealizable. **Performance impact:** Realized edge may be below estimated edge in illiquid or fast-moving markets; consider conservative haircut by tier or spread.

**Summary (Shleifer):** The system acknowledges efficient vs inefficient regimes and scales size by priority, but **limits to arbitrage** are only partly modeled: no explicit persistence of inefficiency, no use of consecutive-loss circuit breaker for sizing, and edge factors in efficient regimes are uncalibrated. Performance can improve by (1) using the circuit breaker to scale down after consecutive losses, (2) validating edge adjustments by regime, and (3) making execution/liquidity constraints explicit in edge or size.

---

### 1.3 Ed Thorp — Kelly, Edge Estimation, Position Sizing

**Lens:** Is edge correctly estimated for binary payoffs? Fractional Kelly, caps, overbetting/underbetting. Link from signal strength to win probability/odds.

**Findings**

- **Kelly and efficiency scaling** ([kelly/engine.py](../src/polytrader/risk/polymarket/kelly/engine.py)): After fractional scaling and regime adjustment, when `use_efficiency_aware_sizing` and `request.priority` are set, `scaled_fraction = scaled_fraction * priority`. **Good:** Priority in [0,1] scales size; avoids overbetting in low-priority (semi-efficient) markets. **Weakness:** Priority is a confidence/importance score, not a direct win-probability or edge input. True Kelly for binary payoff is f* = (p*b - q)/b where p=win prob, q=1-p, b=odds; here we have a **proxy** (strategy confidence, priority). **Performance impact:** If priority is not monotonically related to edge, we can underbet in high-edge or overbet in low-edge; ideally edge would be estimated from historical win rate/odds by regime and then mapped to Kelly.
- **Edge context and regime** ([edge_integration.py](../src/polytrader/risk/polymarket/edge_integration.py), [enhanced_edge_calculator.py](../src/polytrader/risk/polymarket/enhanced_edge_calculator.py)): `estimate_edge_for_bet` accepts `efficiency_score` and `market_regime`; `adjust_for_regime` reduces edge in efficient/bot_dominated. **Good:** Edge is reduced where we assume no edge. **Weakness:** Edge estimate still derives from strategy probability and cost/spread; the binary payoff structure (win 1 unit or lose 1 unit at resolution) is not explicitly used to convert "edge" into win probability. **Performance impact:** Calibration of edge to realized PnL (and win rate by regime) would improve Kelly accuracy; current setup is heuristic.
- **Competition metrics vs Kelly** ([competition.py](../src/polytrader/agents/competition.py)): Score emphasizes Sharpe (40%) and drawdown (20%). **Good:** Fractional Kelly and caps naturally reduce vol and drawdown. **Weakness:** Min 10 trades with 50% Sharpe penalty can push strategies toward more, smaller trades to avoid the penalty; that may conflict with "fewer, higher-conviction" design (e.g. Agent 07 min_priority 0.55, min_horizons_agree 3). **Performance impact:** Need enough trades to clear the bar without diluting quality; tune min_priority and filters so that backtest has &gt;10 trades but still concentrates in high-edge.
- **Backtest BetSizingRequest** ([engine.py](../src/polytrader/backtest/engine.py)): Priority, efficiency_score, market_regime are taken from strategy signal metadata and passed into `BetSizingRequest`; Kelly engine receives them. **Good:** Full chain from strategy to sizing. **Weakness:** If aggregation mixes signals from multiple strategies, priority may come from one contributor only; for non–Agent-07 strategies, priority is absent and efficiency scaling does not apply. **Performance impact:** Consistent only when an efficiency strategy is in the mix; other agents are sized without efficiency-aware scaling.
- **Caps and fractional Kelly** ([kelly/config.py](../src/polytrader/risk/polymarket/kelly/config.py) implied by engine): Base fraction and constraints apply before priority scaling. **Good:** Prevents full-Kelly overbetting. **Weakness:** No explicit "max fraction per market" or "max total exposure" in the reviewed snippets; concentration risk may still be high. **Performance impact:** Verify constraint_enforcer and config cap single-bet and portfolio exposure; otherwise drawdown can spike.

**Summary (Thorp):** Priority-based scaling and regime-based edge reduction are in place and conservative. The main performance gap is that **edge is not tied to actual win probability or binary payoff**; it is a proxy. To improve: (1) calibrate edge (and regime factors) to realized win rate and PnL; (2) ensure min_trades vs conviction trade-off is tuned so competition score is not gamed by low-quality trades; (3) confirm concentration and per-bet caps are enforced in the Kelly pipeline.

---

## Part 2: Joint Review

**Synthesis**

- All three agree: **Competition scoring** (Sharpe 40%, drawdown 20%, etc.) is aligned with risk-adjusted performance; overfitting and bias checks are necessary. Alpha normalization and min-trade threshold should be validated so they do not distort incentives.
- All three agree: **Efficiency score (Agent 07)** must be empirically validated. Without evidence that "inefficient" markets actually deliver higher risk-adjusted returns (e.g. A/B/C backtests, walk-forward), we risk concentrating in noise. Fama: testability; Shleifer: persistence of edge; Thorp: edge calibration.
- All three agree: **Priority and regime** are used correctly in the sizing pipeline (backtest → BetSizingRequest → Kelly → efficiency scaling and edge adjustment). The weak link is calibration: priority and regime factors (0.5, 0.85) are not derived from realized performance.
- Fama and Shleifer: **Circuit breaker** state (consecutive losses per market) is tracked but **not applied** to reduce size on the next bet in that market. This is a concrete gap for drawdown control.
- Shleifer and Thorp: **Edge** is a proxy (strategy probability, costs, regime); it is not yet tied to binary payoff or historical win rate. Calibration by regime and payoff shape would improve Kelly and Sharpe.

**Tensions**

- **Fama:** Prefers strict empirical validation of efficiency score before relying on it. **Shleifer:** Accepts heuristic efficiency if limits to arbitrage (holding period, liquidity) are incorporated. **Resolution:** Keep efficiency scoring but (1) run A/B/C and walk-forward as mandatory checks, and (2) add explicit persistence/execution constraints (e.g. opportunity window, liquidity) so we do not overbet in transient inefficiency.
- **Thorp:** Prefers conservative caps and fractional Kelly. **Fama:** Would allow larger size only if out-of-sample evidence supports it. **Resolution:** Keep caps; improve calibration of edge and regime factors with historical data rather than raising size by default.

**Priorities (agreed, by performance impact)**

1. **Validate efficiency score:** Run A/B/C backtests (inefficient vs efficient subsets) and walk-forward; require &gt;20% better Sharpe (or alpha) on inefficient vs efficient before relying on the score for concentration. Ensures we are trading real inefficiency, not noise.
2. **Use circuit breaker for sizing:** In backtest (and live if applicable), scale down Kelly fraction (e.g. 0.5x) for a market after N (e.g. 3) consecutive losses until a win or cooldown. Uses existing `consecutive_losses_by_market`; reduces drawdown when a market is in a losing streak.
3. **Calibrate edge and regime factors:** Compare realized win rate and PnL to ex-ante edge and regime (efficient/semi/bot_dominated); tune `adjust_for_regime` factors and priority-to-size mapping so that sizing matches realized edge. Enables better Kelly and Sharpe.
4. **Min trades vs conviction:** Ensure Agent 07 (and others) filters (min_priority, min_horizons_agree) are tuned so backtest has ≥10 trades but still focuses on high-conviction setups; avoid diluting quality to game the min-trade penalty.
5. **Alpha normalization and universe:** Review alpha score formula and backtest universe (resolved/closed markets) so that scoring discriminates well and survivorship bias is controlled.

---

## Part 3: Audit Report

### 3.1 Executive Summary

The competition framework, backtest engine, and Kelly/edge stack are **structurally sound**: scoring rewards Sharpe and drawdown, priority and regime flow from strategies into sizing, and efficiency-aware scaling plus regime-based edge reduction are implemented. The main **performance risks** are: (1) the **efficiency score is not empirically validated** as a predictor of alpha, so we may over-concentrate in noise; (2) the **circuit breaker** (consecutive losses per market) is tracked but **not used to reduce size**, missing a direct lever for drawdown; (3) **edge and regime factors** are heuristic and not calibrated to realized win rate or PnL, so Kelly may mis-size. Improving performance therefore requires: validating the efficiency score with A/B/C and walk-forward, applying the circuit breaker to position sizing, and calibrating edge and regime adjustments to historical outcomes.

### 3.2 Issues (Concrete Problems)

| # | Issue | Location / Strategy | Performance impact |
|---|--------|---------------------|--------------------|
| 1 | Efficiency score not validated as predictor of alpha | Agent 07, market_efficiency_scorer, strategy | May concentrate in noise; Sharpe and alpha overstated in backtest if score is wrong. |
| 2 | Circuit breaker (consecutive losses) tracked but not applied to sizing | [engine.py](../src/polytrader/backtest/engine.py) (consecutive_losses_by_market) | Drawdown not reduced when a market has a losing streak; missed lever for competition drawdown score. |
| 3 | Edge and regime factors (0.5, 0.85) uncalibrated | [enhanced_edge_calculator.py](../src/polytrader/risk/polymarket/enhanced_edge_calculator.py) adjust_for_regime | Over- or under-sizing in efficient/semi-efficient regimes; suboptimal Sharpe. |
| 4 | Priority is not win probability; Kelly uses proxy | [kelly/engine.py](../src/polytrader/risk/polymarket/kelly/engine.py), BetSizingRequest | Sizing may not match true edge; underbet or overbet depending on proxy quality. |
| 5 | Alpha score normalization (alpha+0.1)/0.3 may cap discrimination | [competition.py](../src/polytrader/agents/competition.py) | If alpha is often outside [-0.1, 0.2], score compresses; rank may be noisy. |
| 6 | Min 10 trades with 50% Sharpe penalty vs high-conviction filters | CompetitionConfig, Agent 07 min_priority / min_horizons_agree | Risk of either &lt;10 trades (penalty) or diluted quality; needs explicit tuning. |
| 7 | No explicit persistence of inefficiency or execution window in sizing | Agent 07, Kelly | May overbet in markets where edge disappears quickly; drawdown and slippage. |

### 3.3 Weaknesses (Structural / Design Gaps)

- **Efficiency score is heuristic:** Composite of spread, arbitrage tightness, trading patterns, price behavior; not a direct test of "predictable mispricing." Without A/B/C and walk-forward, we do not know if low score predicts higher returns.
- **Circuit breaker state unused:** `consecutive_losses_by_market` is updated on resolution but never read to reduce the next Kelly fraction for that market; design is half-implemented.
- **Edge estimation is proxy-based:** Strategy probability, costs, regime adjustments; no explicit mapping to binary payoff or historical win rate by regime. Kelly optimal fraction is not derived from payoff structure.
- **Regime factors fixed:** 0.5 and 0.85 for efficient/semi_efficient are not estimated from data; robustness across regimes is not validated.
- **Backtest universe and survivorship:** Audit did not confirm that bias checks and ranking use a resolved/closed market universe where required; survivorship could inflate backtest returns.
- **Agent 09 findings carry over:** Portfolio-level risk parity and correlation are absent (see [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md)); cross-market risk is not equalized.

### 3.4 Areas for Improvement (Performance-Focused, Ordered by Impact)

**High impact**

1. **Validate efficiency score:** Run A/B/C backtests (all vs inefficient/semi vs efficient/bot) and walk-forward; require materially better Sharpe or alpha on inefficient subset before relying on Agent 07 for concentration. Document in validation script and competition runbook.
2. **Apply circuit breaker to sizing:** In the backtest loop, when computing Kelly fraction for a market, if `consecutive_losses_by_market.get(market.id, 0) >= 3`, multiply the fraction by 0.5 (or configurable). Ensures the existing state is used for drawdown control.
3. **Calibrate edge and regime factors:** Use historical outcomes (win rate, PnL by regime) to estimate realized edge in efficient/semi/bot_dominated; tune `adjust_for_regime` multipliers and, if possible, priority-to-edge mapping. Re-run backtests to confirm Sharpe/drawdown improvement.

**Medium impact**

4. **Min trades vs conviction:** For Agent 07 (and others with strict filters), tune min_priority and min_horizons_agree on a long enough window so that (a) backtest has ≥10 trades, and (b) filters still remove low-quality setups. Document the trade-off in competition tuning.
5. **Alpha normalization:** Review competition alpha range in practice; if alpha often lies outside [-0.1, 0.2], adjust normalization so the alpha component discriminates better (e.g. wider range or different formula).
6. **Execution and persistence:** In Agent 07 or sizing, incorporate opportunity window or liquidity (e.g. min_opportunity_seconds, spread) explicitly into size or skip logic so we do not overbet in transient inefficiency.

**Lower impact**

7. **Stable regime parameters:** Test 15 min / 3 runs for regime confirmation across different market types; consider data-driven choice (e.g. by volatility or category).
8. **Backtest universe documentation:** Explicitly document whether each competition run uses open-only, resolved-only, or mixed universe; confirm bias detection uses the same universe. Reduces survivorship and inconsistency.

**Excluded (no clear performance rationale)**

- Adding complexity (e.g. more efficiency sub-scores) without evidence it improves Sharpe or drawdown.
- Changing bias or overfitting rules in ways that weaken robustness checks.

---

## References

- [competition.py](../src/polytrader/agents/competition.py) — Scoring weights, min Sharpe/trades, overfitting penalty, bias disqualification.
- [engine.py](../src/polytrader/backtest/engine.py) — Backtest loop, BetSizingRequest, priority/efficiency wiring, circuit breaker state.
- [Kelly engine](../src/polytrader/risk/polymarket/kelly/engine.py) — Efficiency-aware scaling by priority.
- [enhanced_edge_calculator.py](../src/polytrader/risk/polymarket/enhanced_edge_calculator.py) — Regime-based edge adjustment.
- [edge_integration.py](../src/polytrader/risk/polymarket/edge_integration.py) — estimate_edge_for_bet, efficiency_score and market_regime.
- [market_efficiency_strategy.py](../src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py) — Agent 07 strategy and parameters.
- [market_efficiency_scorer.py](../src/polytrader/signals/polymarket/market_efficiency_scorer.py) — Efficiency score calculation.
- [trade_planner.py](../src/polytrader/signals/polymarket/trade_planner.py) — Strategy registration and selection.
- [COMPETITION_FRAMEWORK.md](../PROMPTS/AGENTS/COMPETITION_FRAMEWORK.md) — Rules and metrics.
- [AGENT_07_MARKET_EFFICIENCY.md](../PROMPTS/AGENTS/AGENT_07_MARKET_EFFICIENCY.md) — Agent 07 prompt and design.
- [AGENT_08_TIME_DECAY_STRATEGY.md](../PROMPTS/AGENTS/AGENT_08_TIME_DECAY_STRATEGY.md) — Agent 08 time decay.
- [AGENT_08_universa_tail_risk.md](../PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md) — Agent 08 tail risk and bias requirements.
- [QUICK_REFERENCE_TABLE.md](../PROMPTS/AGENTS/QUICK_REFERENCE_TABLE.md) — Priorities and dependencies.
- [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md) — Agent 09 audit (portfolio layer, edge proxy, risk controls).
