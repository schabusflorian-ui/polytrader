# Market Efficiency Strategy – Implementation Summary

**Version**: 3.0.0  
**Status**: Implemented and tested

## Implemented Enhancements

### 1. Edge concentration
- **efficiency_threshold**: 0.50 (only clearly inefficient markets)
- **min_priority**: 0.65 (high-priority opportunities only)
- **min_edge_ratio**: 1.5 — require `|deviation| >= 1.5 * adaptive_threshold` (meaningful edge)

### 2. Sizing by edge and regime
- **edge_pct**: `abs(deviation)` stored in signal metadata for downstream Kelly/sizing
- **regime_size_multiplier_semi**: 0.65 for SEMI_EFFICIENT (smaller size)
- **regime_size_multiplier**: 1.0 for INEFFICIENT, 0.65 for SEMI_EFFICIENT; included in signal metadata

### 3. Time-to-close sweet spot
- **min_time_to_close_hours**: 24 (avoid last-day noise)
- **max_time_to_close_hours**: 96 (1–4 days to resolution)
- **max_hold_hours**: 72 — time-based exit in risk controls

### 4. Stricter multi-horizon
- **horizon_weights**: (0.2, 0.5, 0.3) for horizons (10, 20, 40) — weighted deviation
- **min_horizons_agree**: `len(horizons)` when `None` (all horizons must agree)
- Weighted deviation: `0.2*dev_10 + 0.5*dev_20 + 0.3*dev_40`; threshold applied to this

### 5. Volatility hard cap
- **high_vol_hard_cap**: 0.25 — no trade if 20-bar volatility >= 0.25
- **high_vol_threshold**: 0.15 — scale confidence by 0.7 when vol >= 0.15

### 6. Risk controls aligned with edge
- **Stop-loss**: -7% (mean reversion failure)
- **Take-profit**: 15% (INEFFICIENT) or 12% (SEMI_EFFICIENT)
- **Time-based exit**: `max_hold_hours` (default 72h) from entry
- Risk controls built in `get_risk_controls_for_signal()`

### 7. Orderbook overlay
- **Boost**: 1.05 when orderbook imbalance supports direction (INEFFICIENT only)
- **Reduce**: 0.92 when orderbook contradicts direction (for sizing)
- Uses `best_bid_size`/`best_ask_size` or `bid_depth`/`ask_depth` for imbalance

### 8. Signal metadata for sizing
Signal metadata includes:
- `edge_pct`, `deviation`, `adaptive_threshold`, `min_edge_ratio`
- `regime_size_multiplier`, `max_hold_hours`
- `efficiency_score`, `regime`, `priority`, `volatility`

## Files modified

- **src/polytrader/signals/polymarket/strategies/market_efficiency_strategy.py**
  - All enhancements above
  - `_orderbook_imbalance_confidence_boost`: added contradiction reduction (0.92)
- **src/polytrader/signals/polymarket/strategies/register_agent07_strategies.py**
  - Default config updated to match (efficiency_threshold 0.50, min_priority 0.65, 24–96h, max_hold 72, high_vol_hard_cap 0.25, horizon_weights, regime_size_multiplier_semi 0.65)

## Tests

- **tests/unit/signals/test_market_efficiency_scorer.py**: all tests passed
- **tests/unit/signals/test_market_efficiency_scorer.py::TestMarketEfficiencyStrategy::test_analyze_returns_strategy_result**: passed
- **tests/integration/test_agent07_market_efficiency.py**: 1 skipped (e.g. DB-dependent), no failures

## Usage

Strategy is registered as **market_efficiency_strategy** (Agent 07) with the above defaults. Override parameters via registry config or strategy constructor for backtest/live tuning.

## Next steps (optional)

- Backtest-driven calibration of thresholds (e.g. efficiency_threshold, min_edge_ratio, 24–96h window)
- Category-specific time windows (e.g. sports 12–72h, politics 24–120h) if backtest supports it
- Temporal overlay: boost/reduce confidence by time-of-day or days-to-resolution from backtests
