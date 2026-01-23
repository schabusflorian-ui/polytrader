# MeanReversionValueStrategy - Research Findings

**Strategy:** Mean Reversion Value Strategy  
**Date:** 2026-01-23  
**Status:** Diagnostic Complete

---

## Data Requirements Analysis

### Required Data
- ✅ **OHLCV Bars:** At least 30 bars (lookback_period)
- ✅ **Outcomes:** At least 1 outcome with valid price
- ✅ **Liquidity:** Market liquidity >= `min_liquidity` threshold
- ⚠️ **Features:** Required for deviation analysis (extracted from OHLCV)

### Minimum Data Requirements
- **Minimum:** 30 OHLCV bars, 1 outcome, liquidity >= threshold
- **Critical:** OHLCV data is required (strategy cannot work without it)

---

## Internal Logic & Blocking Conditions

### All Checks Performed (in order):

1. **Liquidity Check** - Rejects if below threshold
2. **OHLCV Check** - Rejects if < 30 bars
3. **Outcome Analysis** - For each outcome:
   - **Price Validity** - Skips if price <= 0 or >= 1
   - **Feature Extraction** - Extracts price features
   - **Fair Value Calculation** - Calculates fair value from historical data
   - **Z-Score Check** - Rejects if `abs(zscore) < min_deviation_zscore` (2.0)
   - **Noise Detection** - Rejects if deviation is information-driven (not noise)
   - **Reversion Target** - Estimates reversion target
   - **Edge Calculation** - Calculates edge for reversion bet
   - **Edge Check** - Rejects if not a value bet
   - **Confidence Calculation** - Calculates confidence
   - **Orderbook Adjustment** - Adjusts confidence based on orderbook

### Most Likely Blocking Conditions

1. **Insufficient OHLCV Data** - Many markets may not have 30+ bars
2. **Small Deviation** - Price z-score < 2.0 (not deviated enough)
3. **Information-Driven Moves** - Deviation is real information, not noise
4. **Insufficient Edge** - Reversion target doesn't provide enough edge

---

## Threshold Configuration Status

### ⚠️ Does NOT Use Config Thresholds
- Strategy does NOT support `use_config_thresholds` parameter
- Has hardcoded defaults:
  - `min_deviation_zscore=2.0` (2 standard deviations)
  - `max_volume_spike=2.5` (2.5x for noise detection)
  - `mean_reversion_pct=0.8` (80% reversion)
  - `min_edge_threshold=0.05` (5%)
  - `min_liquidity=Decimal("1000")` ($1,000)

### Recommendation
- **Add `use_config_thresholds` support** to match other strategies
- Load thresholds from config file
- Make all thresholds configurable

---

## Market Conditions Analysis

### Required Market Conditions
1. **Significant deviation** - Price z-score >= 2.0 from fair value
2. **Noise-driven move** - Deviation is not information-driven
3. **Sufficient data** - 30+ OHLCV bars for fair value calculation
4. **Positive edge** - Reversion target provides edge

### Market Matching Analysis
- Strategy targets markets with **temporary mispricing**
- Requires sufficient historical data (30+ bars)
- Most markets may not have significant enough deviations
- Strategy is **moderately selective**

---

## Implementation Issues

### ⚠️ Threshold Configuration
- Does not use config file
- Hardcoded thresholds may be too restrictive
- No way to adjust thresholds without code changes

### ⚠️ Data Dependency
- **Critical dependency on OHLCV data**
- Cannot work without 30+ bars
- Many markets may not have sufficient data

### ⚠️ Noise Detection
- Noise detection logic may be too strict
- May reject valid mean reversion opportunities

### ✅ Logic is Sound
- Implementation is correct
- Error handling is appropriate
- Logging is comprehensive (after enhancements)

---

## Recommendations for Fixes

### Immediate Actions
1. **Add Config Support** - Implement `use_config_thresholds` parameter
2. **Reduce Minimum Bars** - Consider lowering from 30 to 20-25 if possible
3. **Make Thresholds Configurable** - All thresholds should load from YAML
4. **Review Noise Detection** - May be too strict

### Long-Term Improvements
1. **Graceful Degradation** - Work with fewer bars if necessary
2. **Improve Fair Value Calculation** - May be too conservative
3. **Better Deviation Detection** - Z-score threshold may be too high

---

## Success Criteria

Strategy should be able to:
- ⚠️ Generate at least 1 signal when tested with 20 markets (depends on data availability)
- ✅ Log why markets are rejected (if any)
- ⚠️ Work with available data (requires 30+ OHLCV bars - may be limiting)
- ⚠️ Use configurable thresholds from YAML file (needs implementation)

**Status:** Needs config support and may need data availability improvements.
