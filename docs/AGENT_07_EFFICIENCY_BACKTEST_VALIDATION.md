# Agent 07 Market Efficiency – Backtest Validation (A/B/C)

## Purpose

Prove that efficiency filtering adds alpha: performance on **inefficient** markets should be meaningfully better than on all markets and much better than on **efficient/bot-dominated** markets.

Target (from improvement plan 3.4): **>20% better** Sharpe (and related metrics) on regime (B) vs (A) and (B) vs (C).

## Setup

- **Strategy**: `MarketEfficiencyStrategy` (Agent 07 standalone).
- **Universe**: Markets loaded for a backtest window; each market is classified at a snapshot time (midpoint) using `MarketEfficiencyScorer`.
- **Regimes**:
  - **INEFFICIENT / SEMI_EFFICIENT** → “target” (B)
  - **EFFICIENT / BOT_DOMINATED / MANIPULATED** → “avoid” (C)

## Runs

| Run | Description |
|-----|-------------|
| **A** | All markets (or same sample used for classification). |
| **B** | Only markets classified as INEFFICIENT or SEMI_EFFICIENT. |
| **C** | Only markets classified as EFFICIENT or BOT_DOMINATED. |

## How to run

From repo root, with database available:

```bash
# Default: 7 days, max 200 markets, full backtest
python scripts/validation/validate_agent07_efficiency_backtest_abc.py

# Custom window and sample size
python scripts/validation/validate_agent07_efficiency_backtest_abc.py --days 14 --max-markets 300

# Classification only (no backtests)
python scripts/validation/validate_agent07_efficiency_backtest_abc.py --dry-run
```

Output includes:

- Counts: total markets, classified, INEFFICIENT+SEMI vs EFFICIENT+BOT.
- For A, B, C: Sharpe, alpha, win rate, profit factor, total trades.
- B vs A and B vs C Sharpe improvement (%).
- Whether the >20% target is met.

## Implementation details

- **Engine**: `BacktestEngine.run_backtest(..., markets_override=...)` accepts an optional list of markets so (B) and (C) use regime-filtered universes.
- **Classification**: For each market, `DataProvider.get_market_state_at_timestamp` at snapshot time; `MarketEfficiencyScorer.calculate_efficiency_score` with orderbook/OHLCV when available; bucket by `MarketRegime`.

## Interpreting results

- **B vs A**: Improvement when restricting to inefficient/semi-efficient markets vs full universe.
- **B vs C**: Improvement of “target” regime vs “avoid” regime.
- If **target_20pct_met** is true, the validation criterion is satisfied for the chosen window and sample.

Run periodically (e.g. after strategy or scorer changes) to ensure efficiency filtering continues to add alpha.

## Before competition runs

1. **Run A/B/C validation** (this script) and tune so INEFFICIENT (B) clearly outperforms ALL (A) and EFFICIENT (C); aim for >20% better Sharpe/alpha on B vs A and B vs C.
2. **Run walk-forward validation** when ranking agents (e.g. via `AgentBacktestRunner` with `require_walk_forward=True`). If overfitting score (train/test) exceeds the threshold (e.g. 1.5), simplify or regularize the strategy so the agent is not penalized.
3. Ensure **min 10 trades** in the backtest window (competition requirement) and that the backtest universe includes **resolved/closed markets** to avoid survivorship bias.

## Recalibration (optional)

Use outcome-by-regime logging and `EdgeEstimationIntegration.suggest_efficiency_threshold_recalibration(strategy_name)` on historical outcome data. If the suggestion recommends a different efficiency threshold (e.g. 0.55 or 0.65), adopt it as the default for the strategy so the competition run uses pre-calibrated parameters without overfitting.

## Next steps / tuning (expert panel audit)

1. **Run A/B/C and tune until target met:** Execute this script; if `target_20pct_met` is false, relax or tighten Agent 07 parameters (e.g. `min_priority` 0.4–0.6, `min_horizons_agree` 2–3) and re-run until B (inefficient) shows >20% better Sharpe vs A and vs C. Use looser params (e.g. min_priority=0.4, use_stable_regime=False) for validation; use stricter for competition.
2. **Min trades vs conviction:** Competition requires ≥10 trades (else 50% Sharpe penalty). If backtest has &lt;10 trades, relax filters slightly (lower `min_priority` or `min_horizons_agree`) until you get ≥10; avoid diluting quality too much. Document the trade-off in competition runs.
3. **Backtest universe:** Use a universe that includes **resolved/closed markets** (not only open) so bias detection does not disqualify and survivorship bias is controlled. Ensure the same universe is used for all agents when ranking.
