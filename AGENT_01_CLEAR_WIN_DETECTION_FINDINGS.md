# ClearWinDetection - Research Findings

**Strategy:** Clear Win Detection  
**Date:** 2026-01-23  
**Status:** Diagnostic Complete

---

## Data Requirements Analysis

### Required Data
- ✅ **Outcomes:** At least 2 outcomes with valid prices (0 < price < 1)
- ✅ **Liquidity:** Market liquidity >= `min_liquidity` threshold
- ⚠️ **OHLCV Bars:** Not required (strategy works without)

### Minimum Data Requirements
- **Minimum:** 2 outcomes with valid prices, liquidity >= threshold
- **No OHLCV requirement** - strategy is price-based only

---

## Internal Logic & Blocking Conditions

### All Checks Performed (in order):

1. **Outcomes Check** - Rejects if no outcomes
2. **Liquidity Check** - Rejects if below threshold
3. **Valid Prices Check** - Filters outcomes with 0 < price < 1
4. **Outcome Count Check** - Rejects if < 2 valid prices
5. **Margin Calculation** - Calculates margin between top 2 outcomes
6. **Margin Check** - Rejects if margin > `max_margin` (default 0.15)
7. **Probability Check** - Rejects if top_price < `min_probability` (default 0.75)
8. **Edge Calculation** - Calculates edge using estimated true probability
9. **Edge Check** - Rejects if not a value bet

### Most Likely Blocking Conditions

1. **High Margin** - Most markets don't have clear winners (margin > 15%)
2. **Low Top Price** - Top outcome may not be > 75% probability
3. **Insufficient Edge** - Even with clear winner, edge may be too small

---

## Threshold Configuration Status

### ⚠️ Does NOT Use Config Thresholds
- Strategy does NOT support `use_config_thresholds` parameter
- Has hardcoded defaults:
  - `max_margin=0.15` (15%)
  - `min_probability=0.75` (75%)
  - `min_edge_threshold=0.05` (5%)
  - `min_liquidity=Decimal("10000")` ($10,000)

### Recommendation
- **Add `use_config_thresholds` support** to match other strategies
- Load thresholds from config file
- Make all thresholds configurable

---

## Market Conditions Analysis

### Required Market Conditions
1. **Binary or multi-outcome market** with at least 2 outcomes
2. **Clear winner** - margin between top 2 outcomes <= 15%
3. **High probability** - top outcome price >= 75%
4. **Positive edge** - estimated true probability > market price

### Market Matching Analysis
- Strategy targets markets with **clear favorites**
- Most markets are competitive (high margin) - strategy will reject them
- Strategy is **very selective** by design

---

## Implementation Issues

### ⚠️ Threshold Configuration
- Does not use config file
- Hardcoded thresholds may be too restrictive
- `min_liquidity` default is $10,000 (very high)

### ✅ Logic is Sound
- Implementation is correct
- Error handling is appropriate
- Logging is comprehensive (after enhancements)

---

## Recommendations for Fixes

### Immediate Actions
1. **Add Config Support** - Implement `use_config_thresholds` parameter
2. **Lower Default Liquidity** - $10,000 is very high, should match config ($500)
3. **Make Thresholds Configurable** - All thresholds should load from YAML

### Long-Term Improvements
1. **Adjust Strategy Selectivity** - May be too selective for current market conditions
2. **Improve Edge Estimation** - Current estimation is conservative
3. **Add More Logging** - Track why markets are rejected

---

## Success Criteria

Strategy should be able to:
- ✅ Generate at least 1 signal when tested with 20 markets (if clear winners exist)
- ✅ Log why markets are rejected (if any)
- ✅ Work with available data (only needs outcomes + prices)
- ⚠️ Use configurable thresholds from YAML file (needs implementation)

**Status:** Needs config support implementation.
