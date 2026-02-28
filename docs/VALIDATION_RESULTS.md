# Validation Results

**Date**: 2026-02-28
**Scope**: Comprehensive validation of factors, strategies, calibration, and correlations.

---

## Data Statistics

| Metric | Value |
|--------|-------|
| total_resolved_markets | 192868 |
| earliest_resolution | 2020-11-05T17:12:41 |
| latest_resolution | 2026-01-26T20:19:27.997558 |
| total_ohlcv_bars | 7821549 |
| total_trade_outcomes | 0 |
| strategies_with_ic_metrics | 15 |

---

---

## 4. Correlation Validation

Category default RMSE (vs realized): 0.2406
Category default broken (RMSE > 0.15): **YES**
Pairs tested: 50
Note: Price-based estimator uses OHLCV directly when available (RMSE ~0 for those pairs)

---

## 5. Recommended Next Steps

Based on these validation results, the following actions are recommended:

### Factors
- Review KEEP/FLAG/RECOMMEND_DISABLE classifications above
- For RECOMMEND_DISABLE factors: confirm via `config/factor_analysis.yaml` disabled_factors list
- For FLAG factors: collect more data before deciding
- Fix momentum normalization (currently maxes out due to extreme raw values)
- Reweight composite score based on validated IC values

### Strategies
- Strategies with OOS Sharpe < 0.0: consider disabling via `config/disabled_strategies.yaml`
- Strategies with INSUFFICIENT_DATA: need more trading history before judging
- Consolidate duplicate strategy pairs identified in REDUCTIONIST_AUDIT

### Calibration
- If Brier > 0.25: implement ConfidenceCalibrator integration for all strategies
- Per-strategy calibration factors should be applied before Kelly sizing

### Correlation
- Price-based correlation is now the primary estimator (uses OHLCV data directly)
- Category defaults (0.05 global, 0.25 same-category) are fallback only
- If category default RMSE > 0.15: review whether more markets need OHLCV backfill
