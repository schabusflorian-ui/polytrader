# Independent Review: Investment Manager at Universa

**Panel:** Universa Tail Risk Expert Audit  
**Expert:** Investment manager at Universa (portfolio management, sizing, risk limits, backtest vs live)

---

## (a) Strengths

1. **Clear, auditable rule.** One strategy, one rule: tail = price ≤ threshold, optionality = 1/price ≥ multiplier. Easy to explain to risk and operations; easy to backtest and debug. No black box.

2. **Defensive data handling.** The strategy checks for missing outcomes, liquidity, volume, end_date, and returns `no_signal` with a reason. That avoids runtime errors and makes logs interpretable. In production, defensive checks prevent bad orders.

3. **Risk controls are implemented in code.** Stop, take-profit, and time exit are created in `get_risk_controls_for_signal()`. They are not optional or manual—every signal gets them. That is operationally correct for a tail strategy.

4. **Walk-forward and bias script exist.** `run_universa_tail_risk_walk_forward.py` runs backtest + walk-forward + bias checks and gates on overfitting_score < 1.5 and bias_detection.is_valid(). That is the right process before turning on live or paper; we can run it regularly.

5. **Ex-ante only.** No resolution or future data in the signal. That keeps backtest and live aligned and avoids disqualification in the competition. Operationally, we are not relying on data that would not be available at trade time.

---

## (b) Weaknesses and risks

1. **Backtest vs live gap: execution and liquidity.** Backtest assumes we can trade at the outcome price. In live, illiquid tail outcomes can have wide spreads; we may pay more than mid or fail to fill. The min liquidity/volume filters help but are coarse. We should monitor fill rates and slippage when we run this live and tighten filters if needed.

2. **No per-strategy or per-agent position cap in the handover.** The strategy emits signals; something else sizes and allocates. If that layer does not cap tail_risk_optionality (e.g. max 5% of equity in this strategy, or max N positions), we could end up with too much capital in tail bets. One string of losing tails would then hurt. Need to confirm caps in the risk/execution stack.

3. **Fixed 60-day exit.** All positions get the same 60-day time exit regardless of when the market resolves. So we might exit before resolution (losing the option) or hold decaying optionality for too long. Operationally we also need to track many different expiry dates; resolution-aware exit would simplify and improve PnL.

4. **Volatility regime is off by default.** So we are buying tail optionality in all regimes. In calm markets, tail options are often fairly priced; we may lose to decay more often. In stress, we may not have enough vol filter to concentrate size when it matters. We should backtest with `require_high_vol_regime=True` and compare; if it improves Sharpe, consider making it default.

5. **Single strategy; no diversification across tail "types."** All tail signals are the same rule. In practice we might want to diversify by category (e.g. politics vs crypto) or by time-to-resolution. The current design does not differentiate; that is fine for v1 but we should monitor concentration (e.g. too many tails in one category) and add limits if needed.

---

## (c) Concrete improvements (performance / robustness)

1. **Make time-based exit resolution-aware.** In `get_risk_controls_for_signal()`, compute days until resolution from `market.end_date` and set `time_based_exit_at` to min(now + 60 days, resolution_date - 1 day). That improves payoff capture and avoids holding dead optionality. Component: `tail_risk_strategy.py`.

2. **Document or implement position/capital caps for tail_risk_optionality.** Either in the risk layer, agent config, or execution: cap total capital in this strategy (e.g. 5–10% of equity) and/or max number of open tail positions. Document the cap and run backtest with it so we know the impact. Component: risk/execution or agent registration.

3. **Run walk-forward and bias script in CI or before deploy.** Ensure `run_universa_tail_risk_walk_forward.py` is run before any paper or live deployment and that the gate (overfitting_score < 1.5, bias valid) is enforced. Add it to a checklist or automation. Component: process/docs.

4. **Backtest with require_high_vol_regime=True.** Compare Sharpe, drawdown, and trade count vs default (False). If True improves risk-adjusted returns, change default or add a "conservative" preset that uses it. Component: `auto_register.py` default_config and/or backtest runs.

5. **Add monitoring for concentration.** When running live or paper, track concentration of tail positions by category and by time-to-resolution. If one category or horizon dominates, consider adding soft limits or alerts so we do not have all our tail risk in one bucket. Component: monitoring/dashboard or risk layer.
