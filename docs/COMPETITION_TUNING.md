# Competition Tuning

Short guide for tuning agents and backtest setup so competition ranking is fair and performance-focused. Based on the expert panel audit and competition framework.

## Min trades vs conviction

- **Rule:** Competition requires **≥10 trades** per agent in the backtest window; otherwise a 50% Sharpe penalty is applied.
- **Trade-off:** Strict filters (e.g. Agent 07 `min_priority=0.55`, `min_horizons_agree=3`) can yield &lt;10 trades; looser filters yield more trades but may dilute quality.
- **What to do:**
  1. Run the competition backtest (or single-agent backtest) and check `total_trades`.
  2. If &lt;10: relax filters slightly (e.g. lower `min_priority` to 0.5, or `min_horizons_agree` to 2) and re-run until ≥10.
  3. Avoid relaxing so much that Sharpe or drawdown worsen; aim for "≥10 trades with high conviction."
  4. Document the chosen parameters in the run so results are reproducible.

## Backtest universe (survivorship bias)

- **Rule:** Bias detection can disqualify agents; survivorship bias (testing only on markets that survived to the present) inflates backtest returns.
- **What to do:**
  1. Use a backtest universe that includes **resolved/closed markets** (not only currently open markets) when ranking agents.
  2. Ensure the **same universe** is used for all agents in a given competition run so ranking is comparable.
  3. If your data provider supports it, load markets that had resolution data in the backtest window so outcomes are known and bias checks (e.g. survivorship) can run correctly.
  4. Document the universe (e.g. "resolved markets in 2026-01-01 to 2026-01-31") in competition run reports.

## Alpha score normalization

- Competition normalizes alpha to 0–1 using a configurable range: `CompetitionConfig.alpha_min` (default -0.1) and `alpha_max` (default 0.2).
- If your backtests routinely produce alpha outside [-0.1, 0.2], adjust these so the alpha component discriminates better:
  - Example: if alpha is often in [-0.05, 0.15], keep or narrow the range.
  - Example: if alpha is often in [-0.2, 0.3], set `alpha_min=-0.2`, `alpha_max=0.3` when constructing `CompetitionConfig`.

## Regime factors (edge calculator)

- `EnhancedEdgeCalculator` multiplies edge by **efficient_regime_factor** (default 0.5) for efficient/bot_dominated regimes and **semi_efficient_regime_factor** (default 0.85) for semi_efficient.
- These are configurable in the constructor; tune them using historical outcome data (e.g. realized win rate or PnL by regime) so that sizing matches realized edge. Use outcome-by-regime logging and `suggest_efficiency_threshold_recalibration` where available.

## References

- [EXPERT_PANEL_AUDIT_STRATEGIES_AND_APPROACH.md](EXPERT_PANEL_AUDIT_STRATEGIES_AND_APPROACH.md) — Audit issues and improvements.
- [AGENT_07_EFFICIENCY_BACKTEST_VALIDATION.md](AGENT_07_EFFICIENCY_BACKTEST_VALIDATION.md) — A/B/C validation and next steps.
- [competition.py](../src/polytrader/agents/competition.py) — `CompetitionConfig`, `rank_agents`.
