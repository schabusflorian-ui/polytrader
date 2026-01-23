# MomentumValueStrategy - Research Findings

**Strategy:** Momentum Value Strategy  
**Date:** 2026-01-23  
**Status:** Diagnostic Complete

---

## Data Requirements Analysis

### Required Data
- ✅ **OHLCV Bars:** At least 20 bars (lookback_period)
- ✅ **Outcomes:** At least 1 outcome with valid price
- ✅ **Liquidity:** Market liquidity >= `min_liquidity` threshold
- ⚠️ **Features:** Required for momentum analysis (extracted from OHLCV)

### Minimum Data Requirements
- **Minimum:** 20 OHLCV bars, 1 outcome, liquidity >= threshold
- **Critical:** OHLCV data is required (strategy cannot work without it)

---

## Internal Logic & Blocking Conditions

### All Checks Performed (in order):

1. **Liquidity Check** - Rejects if below threshold
2. **OHLCV Check** - Rejects if < 20 bars
3. **Outcome Analysis** - For each outcome:
   - **Price Validity** - Skips if price <= 0 or >= 1
   - **Feature Extraction** - Extracts momentum features
   - **Momentum Strength** - Rejects if < `min_momentum_strength` (0.02)
   - **Momentum Consistency** - Rejects if < `min_momentum_consistency` (0.7)
   - **Volume Confirmation** - Rejects if volume_spike < `min_volume_confirmation` (1.5)
   - **Target Price Estimation** - Estimates where momentum is heading
   - **Edge Calculation** - Calculates edge vs current price
   - **Edge Check** - Rejects if not a value bet
   - **Confidence Calculation** - Calculates confidence from features
   - **Orderbook Adjustment** - Adjusts confidence based on orderbook

### Most Likely Blocking Conditions

1. **Insufficient OHLCV Data** - Many markets may not have 20+ bars
2. **Weak Momentum** - Momentum strength < 2% per bar
3. **Inconsistent Momentum** - Less than 70% of moves in same direction
4. **Low Volume Confirmation** - Volume not increasing with momentum
5. **Insufficient Edge** - Target price doesn't provide enough edge

---

## Threshold Configuration Status

### ⚠️ Does NOT Use Config Thresholds
- Strategy does NOT support `use_config_thresholds` parameter
- Has hardcoded defaults:
  - `min_momentum_strength=0.02` (2%)
  - `min_momentum_consistency=0.7` (70%)
  - `min_volume_confirmation=1.5` (1.5x)
  - `min_edge_threshold=0.05` (5%)
  - `min_liquidity=Decimal("1000")` ($1,000)

### Recommendation
- **Add `use_config_thresholds` support** to match other strategies
- Load thresholds from config file
- Make all thresholds configurable

---

## Market Conditions Analysis

### Required Market Conditions
1. **Strong momentum** - Price moving consistently in one direction
2. **Volume confirmation** - Volume increasing with momentum
3. **Sufficient data** - 20+ OHLCV bars for analysis
4. **Positive edge** - Target price provides edge vs current price

### Market Matching Analysis
- Strategy targets markets with **strong trends**
- Requires sufficient historical data (20+ bars)
- Most markets may not have strong enough momentum
- Strategy is **moderately selective**

---

## Implementation Issues

### ⚠️ Threshold Configuration
- Does not use config file
- Hardcoded thresholds may be too restrictive
- No way to adjust thresholds without code changes

### ⚠️ Data Dependency
- **Critical dependency on OHLCV data**
- Cannot work without 20+ bars
- Many markets may not have sufficient data

### ✅ Logic is Sound
- Implementation is correct
- Error handling is appropriate
- Logging is comprehensive (after enhancements)

---

## Recommendations for Fixes

### Immediate Actions
1. **Add Config Support** - Implement `use_config_thresholds` parameter
2. **Reduce Minimum Bars** - Consider lowering from 20 to 10-15 if possible
3. **Make Thresholds Configurable** - All thresholds should load from YAML

### Long-Term Improvements
1. **Graceful Degradation** - Work with fewer bars if necessary
2. **Improve Momentum Detection** - May be too strict
3. **Better Volume Analysis** - Volume confirmation may be too restrictive

---

## Success Criteria

Strategy should be able to:
- ⚠️ Generate at least 1 signal when tested with 20 markets (depends on data availability)
- ✅ Log why markets are rejected (if any)
- ⚠️ Work with available data (requires 20+ OHLCV bars - may be limiting)
- ⚠️ Use configurable thresholds from YAML file (needs implementation)

**Status:** Needs config support and may need data availability improvements.
