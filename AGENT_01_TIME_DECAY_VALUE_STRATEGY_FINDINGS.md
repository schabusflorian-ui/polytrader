# TimeDecayValueStrategy - Research Findings

**Strategy:** Time Decay Value Strategy  
**Date:** 2026-01-23  
**Status:** Diagnostic Complete

---

## Data Requirements Analysis

### Required Data
- ✅ **OHLCV Bars:** At least 20 bars (lookback_period)
- ✅ **Outcomes:** At least 1 outcome with valid price
- ✅ **Liquidity:** Market liquidity >= `min_liquidity` threshold
- ✅ **End Date:** Market must have `end_date` for time-to-close calculation
- ⚠️ **Features:** Required for stability and convergence analysis

### Minimum Data Requirements
- **Minimum:** 20 OHLCV bars, 1 outcome, liquidity >= threshold, end_date
- **Critical:** OHLCV data and end_date are required

---

## Internal Logic & Blocking Conditions

### All Checks Performed (in order):

1. **Liquidity Check** - Rejects if below threshold
2. **End Date Check** - Rejects if no end_date
3. **Time to Close Check** - Rejects if outside window (1-24 hours default)
4. **OHLCV Check** - Rejects if < 20 bars
5. **Outcome Analysis** - For each outcome:
   - **Price Validity** - Skips if price <= 0 or >= 1
   - **Feature Extraction** - Extracts time and price features
   - **Stability Check** - Rejects if stability_score < `min_stability_score` (0.7)
   - **Convergence Detection** - Checks for convergence trend
   - **Final Price Estimation** - Estimates final price at close
   - **Edge Calculation** - Calculates edge vs current price
   - **Edge Check** - Rejects if not a value bet
   - **Confidence Calculation** - Calculates confidence
   - **Orderbook Adjustment** - Adjusts confidence based on orderbook

### Most Likely Blocking Conditions

1. **Insufficient OHLCV Data** - Many markets may not have 20+ bars
2. **Time Window** - Market may not be in 1-24 hour window
3. **Low Stability** - Price may be too volatile (stability < 0.7)
4. **No Convergence** - Price may not be converging toward final value
5. **Insufficient Edge** - Final price estimate doesn't provide enough edge

---

## Threshold Configuration Status

### ⚠️ Does NOT Use Config Thresholds
- Strategy does NOT support `use_config_thresholds` parameter
- Has hardcoded defaults:
  - `max_time_to_close_hours=24.0` (24 hours)
  - `min_time_to_close_hours=1.0` (1 hour)
  - `min_stability_score=0.7` (70%)
  - `min_trend_strength=0.02` (2%)
  - `min_edge_threshold=0.05` (5%)
  - `min_liquidity=Decimal("1000")` ($1,000)

### Recommendation
- **Add `use_config_thresholds` support** to match other strategies
- Load thresholds from config file
- Make all thresholds configurable

---

## Market Conditions Analysis

### Required Market Conditions
1. **Near close** - 1-24 hours until market closes
2. **Price stability** - Price is converging (not too volatile)
3. **Convergence trend** - Price moving toward final value
4. **Sufficient data** - 20+ OHLCV bars for analysis
5. **Positive edge** - Final price estimate provides edge

### Market Matching Analysis
- Strategy targets markets **near resolution**
- Requires specific time window (1-24 hours)
- Most markets may not be in this window
- Strategy is **very selective** by design

---

## Implementation Issues

### ⚠️ Threshold Configuration
- Does not use config file
- Hardcoded thresholds may be too restrictive
- No way to adjust thresholds without code changes

### ⚠️ Data Dependency
- **Critical dependency on OHLCV data**
- Cannot work without 20+ bars
- Requires end_date (some markets may not have it)

### ⚠️ Time Window Restriction
- Very narrow time window (1-24 hours)
- Most markets may not be in this window
- Strategy is very selective by design

### ✅ Logic is Sound
- Implementation is correct
- Error handling is appropriate
- Logging is comprehensive (after enhancements)

---

## Recommendations for Fixes

### Immediate Actions
1. **Add Config Support** - Implement `use_config_thresholds` parameter
2. **Widen Time Window** - Consider expanding from 1-24h to 0.5-48h
3. **Make Thresholds Configurable** - All thresholds should load from YAML
4. **Review Stability Threshold** - May be too strict

### Long-Term Improvements
1. **Graceful Degradation** - Work with fewer bars if necessary
2. **Improve Convergence Detection** - May be too strict
3. **Better Final Price Estimation** - May be too conservative

---

## Success Criteria

Strategy should be able to:
- ⚠️ Generate at least 1 signal when tested with 20 markets (depends on time window and data)
- ✅ Log why markets are rejected (if any)
- ⚠️ Work with available data (requires 20+ OHLCV bars and end_date - may be limiting)
- ⚠️ Use configurable thresholds from YAML file (needs implementation)

**Status:** Needs config support and may need time window/data availability improvements.
