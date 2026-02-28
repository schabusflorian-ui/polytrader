# Regime Detection Assessment

Assessment of the market regime detection system as of 2026-02-28.

## Current Architecture

The regime detection system uses a **multi-layered, partially consolidated architecture**:

| Component | File | Regimes | Purpose |
|-----------|------|---------|---------|
| **Unified types** | `core/types.py` | 17 `MarketRegime` + 5 `RiskRegime` + 3 `KellyRegime` | Ground truth enum definitions |
| **Canonical detector** | `signals/polymarket/regime_detector.py` | 6 local | Live signal generation |
| **Backtest detector** | `backtest/regime_detector.py` | 7 local (ADX, Hurst, vol percentile) | Historical simulation |
| **Markov model** | `analytics/regime/markov_regime_model.py` | 6 local | Strategy selection + forecasting |
| **Resolution path** | `analytics/regime/resolution_path_model.py` | 8 states | Market resolution dynamics |
| **Portfolio state machine** | `analytics/regime/portfolio_state_machine.py` | 8 states | Position lifecycle (decision tree, not statistical) |
| **Regime service** | `core/regime_service.py` | Unified output | Consolidation layer |
| **Stability filter** | `signals/polymarket/stable_regime_provider.py` | Any | Whipsaw reduction (15min + 3 consecutive) |
| **Strategy selector** | `signals/polymarket/regime_strategy_selector.py` | Uses Markov | Strategy weighting per regime |

**Consolidation status: ~70% complete.** `core/types.py` is the single source of truth for enums. Local enums in individual detectors exist for backward compatibility.

## Detection Methodology

The canonical detector (`signals/polymarket/regime_detector.py`) uses threshold-based scoring on 5 metrics:

| Metric | Source | Purpose |
|--------|--------|---------|
| Volatility | Returns std dev | Detect high/low volatility |
| Trend strength | R-squared of linear regression (0-1) | Detect trending markets |
| Volume profile | Trade volume analysis | Distinguish active vs quiet |
| Mean reversion score | Range/std ratio | Detect mean-reverting |
| Autocorrelation | Lag-1 return correlation | Confirm trend/reversion |

**Classification rules** (simplified):
- `trend_strength > 0.6` -> TRENDING
- `mean_rev_score > 0.6 AND trend < 0.4` -> MEAN_REVERTING
- `volatility > 0.03` -> VOLATILE
- `volatility < 0.01` -> STABLE
- `trend > 0.5 AND volatility > 0.02` -> TRENDING_VOLATILE
- Default (0.5 confidence) -> NORMAL

## Accuracy Assessment

**No accuracy measurement exists.** This is a fundamental limitation.

### Why measurement is hard

Regime labels are **not directly observable** — there is no external "ground truth" for what regime the market is in. Confidence scores are derived from the classification logic itself (max of regime scores), not validated against outcomes.

### Why this is acceptable for now

The regime detector is primarily used for:
1. **Strategy weighting** — choosing which strategies to emphasize
2. **Risk scaling** — adjusting position sizes and limits
3. **Kelly fraction** — adjusting bet sizing (calm=1.0x, volatile=0.7x, crisis=0.4x)

These are **hedge-style adjustments** (reduce risk in uncertainty), so even an inaccurate detector provides value by being conservative in volatile conditions. The cost of a false "crisis" detection (reduced positions) is lower than the cost of missing a real crisis (unhedged exposure).

### Proposed accuracy tracking (future work)

1. **Hindsight validation**: After a regime period ends, check if strategies matched to that regime outperformed mismatched strategies. This tests whether the regime label was actionable, even if not "correct."

2. **Regime stability metric**: Track how often regime classification flips within 24 hours. High flip rate indicates noise. Current stability filter (StableRegimeProvider) requires 15 minutes + 3 consecutive observations before confirming a change.

3. **Regime-conditional returns**: Verify that detected regimes exhibit expected statistical properties:
   - HIGH_VOLATILITY regime should have higher realized volatility
   - TRENDING regime should have stronger autocorrelation
   - MEAN_REVERTING should show lower Hurst exponent

4. **A/B testing**: Compare system performance with regime-based strategy weighting enabled vs disabled. If regime detection adds value, the regime-aware system should outperform.

## Known Limitations

1. **Fixed thresholds** — Not adaptive to market conditions. The 0.03 volatility threshold for VOLATILE may be too high or low depending on the asset class.
2. **No cross-validation** — Thresholds were not calibrated against historical data.
3. **Multiple local enums** — While core/types.py is the ground truth, individual detectors still maintain local enum mappings for backward compatibility.
4. **Stability filter is optional** — Not integrated into the default RegimeService flow.

## Recommendations

| Priority | Action |
|----------|--------|
| **High** | Make StableRegimeProvider the default in RegimeService |
| **High** | Add regime-conditional return tracking (item 3 above) |
| **Medium** | Consolidate backtest detector into canonical detector with optional technical indicators |
| **Medium** | Add regime stability metric to monitoring dashboard |
| **Low** | Implement A/B test framework for regime-aware vs regime-agnostic comparison |

## Related Files

- `src/polytrader/core/types.py` — Unified type definitions
- `src/polytrader/core/regime_service.py` — Consolidation layer
- `src/polytrader/signals/polymarket/regime_detector.py` — Canonical detector
- `src/polytrader/signals/polymarket/stable_regime_provider.py` — Whipsaw filter
- `src/polytrader/signals/polymarket/regime_strategy_selector.py` — Strategy weighting
- `src/polytrader/analytics/regime/` — Advanced models (Markov, resolution, state machine)
