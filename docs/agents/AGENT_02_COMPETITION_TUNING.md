# Agent 2 Competition Tuning

**Purpose**: Document category/regime defaults and Kelly config for maximizing competition score (Sharpe 40%, drawdown 20%, alpha 20%, win rate 10%, profit factor 10%).

## Category Filter (ex-ante)

- **blocked_categories**: Default `("sports",)`. Contrarian works better in politics/entertainment; sports are more efficient.
- **allowed_categories**: Default `()`. If non-empty, only these categories are traded.
- Tune: If backtest has < 10 trades, relax (e.g. allow one more category or set blocked_categories=()).

## Regime Filter

- Strategies use `AdaptiveParameterOptimizer.get_optimal_parameters_from_df()` when OHLCV is available (>= 10 bars).
- **Skip**: `TRENDING_UP`, `TRENDING_DOWN` (contrarian loses in trends).
- **Regime boost**: MEAN_REVERTING/CHOPPY = 1.0, HIGH_VOLATILITY = 0.5, else 0.8 (applied to confidence).
- Tune: If < 10 trades, soften to confidence multiplier instead of skip (e.g. multiply by 0.4 instead of return empty).

## Signal Metadata (Kelly / backtest engine)

- **priority**: 0–1, from confidence × category_boost × regime_boost. Backtest engine passes to `BetSizingRequest`; Kelly scales size when `use_efficiency_aware_sizing=True`.
- **regime**: String (e.g. mean_reverting, high_volatility). Used for regime-aware risk controls and optional sizing.
- **edge_estimate_for_sizing**: 0–0.25. Kelly engine uses for win_prob when present.

## Regime-Aware Risk Controls

| Regime           | Stop  | Take-profit | Max holding |
|------------------|-------|-------------|-------------|
| high_volatility  | -8%   | +25%        | 5 days      |
| mean_reverting / choppy | -12% | +35%   | 7 days      |
| trending_up/down | -10%  | +20%        | 3 days      |
| unknown          | -10%  | +30%        | 5–7 days    |

## Backtest / Kelly Configuration

- **use_efficiency_aware_sizing**: Set `True` in Kelly config when running Agent 2 (or competition) backtests so that `priority` from signal metadata scales position size.
- Verify in backtest wiring that the Kelly engine passed to the backtest uses this config (see `src/polytrader/backtest/engine.py` and `src/polytrader/risk/polymarket/kelly/config.py`).

## Min Trades and Overfitting

- **Min 10 trades**: Competition applies 50% Sharpe penalty if total_trades < 10. Relax category or regime filters if needed to reach >= 10 trades.
- **Overfitting < 1.5**: Walk-forward overfitting_score must stay below 1.5 or Sharpe is penalized. Tighten entry (e.g. higher min confidence) or reduce parameter search if overfitting is high.

## Strategies Updated

- contrarian_strategy.py
- contrarian_strategy_enhanced.py
- sentiment_mean_reversion_strategy.py
- sentiment_divergence_strategy.py
- volatility_sentiment_strategy.py

All accept `blocked_categories`, `allowed_categories`, and (where applicable) `use_regime_filter` in constructor; all set `priority`, `regime`, and `edge_estimate_for_sizing` in signal metadata; all use regime-aware `get_risk_controls_for_signal()`.

## Next Step: Backtest + Walk-Forward

Run Agent 2 backtest and walk-forward to verify:

- **>= 10 trades** (else 50% Sharpe penalty). If below, relax `blocked_categories` or regime filter (e.g. confidence multiplier instead of skip).
- **Overfitting < 1.5**. If above, tighten entry (e.g. higher min confidence) or reduce parameter search.

Example: `python3 scripts/backtest/backtest_agent_02_standalone.py` (or full competition backtest workflow). Ensure Kelly config has `use_efficiency_aware_sizing=True` when running Agent 2.
