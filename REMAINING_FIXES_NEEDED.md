# Remaining Fixes Needed

## Summary

The pipeline fixes are complete, but **strategy-level issues** remain that prevent signal generation. Here's what still needs to be fixed:

---

## 🔴 Critical Issue #1: Strategy Defaults to Market Price

**File**: `src/polytrader/signals/polymarket/strategies/value_based_market_selection.py`

**Problem**: 
```python
estimated_prob = current_price  # Default to market price
```

When no category priors, OHLCV data, or features are available, the strategy defaults to `estimated_prob = market_price`, resulting in **zero edge**.

**Impact**: Even with permissive thresholds, strategies can't find edge if they default to market price.

**Fix Needed**:
1. **Add fallback edge detection** when data is sparse:
   - Use price extremes (very low/high prices might be mispriced)
   - Use category priors even if sparse (better than nothing)
   - Use shorter lookback periods if full data unavailable
   - Add small random perturbation for testing (temporary)

2. **Make probability estimation more aggressive**:
   - If price < 0.3, assume some edge (undervalued)
   - If price > 0.7, assume some edge (overvalued)
   - Use mean reversion assumptions when data is limited

---

## 🔴 Critical Issue #2: Category Prior Calculator Initialization

**File**: `src/polytrader/signals/polymarket/strategies/value_based_market_selection.py`

**Problem**: Need to verify `CategoryPriorCalculator` and `FeatureExtractor` are properly initialized.

**Check Needed**:
- Is `self.prior_calculator` initialized in `__init__`?
- Is `self.feature_extractor` initialized in `__init__`?
- Are they `None` when they should have values?

**Fix**: Ensure both are initialized, or add fallback logic when they're unavailable.

---

## 🔴 Critical Issue #3: OHLCV Data Requirements Too Strict

**File**: `src/polytrader/signals/polymarket/strategies/value_based_market_selection.py`

**Problem**: Strategy requires `lookback_period=20` bars for historical mean calculation:
```python
if len(prices) >= self.lookback_period:  # Requires 20 bars
```

Many markets may not have 20 bars of OHLCV data.

**Fix Needed**:
- Reduce minimum bar requirement (e.g., use 5 bars minimum)
- Use whatever data is available, even if less than ideal
- Weight confidence based on available data (less data = lower confidence, but still try)

---

## 🟡 Issue #4: Other Strategies Need Investigation

**Strategies to Check**:
1. `TimeDecayStrategy` - May have restrictive internal checks
2. `OrderFlowStrategy` - May require specific data
3. `ClearWinDetection` - May have similar default-to-price issues

**Action**: Each strategy should be investigated using the diagnostic script.

---

## 🟡 Issue #5: Feature Extraction May Be Failing Silently

**File**: `src/polytrader/signals/polymarket/strategies/value_based_market_selection.py`

**Problem**: Feature extraction has try/except that may silently fail:
```python
try:
    features = self.feature_extractor.extract(...)
except Exception as e:
    logger.warning("feature_extraction_failed", ...)
    features = None
```

**Fix Needed**:
- Add more detailed logging about why feature extraction fails
- Verify `FeatureExtractor` is working correctly
- Add fallback features when extraction fails

---

## 🟡 Issue #6: Category Priors May Not Be Loaded

**Problem**: Category priors might not exist in database or might not be initialized.

**Check Needed**:
- Verify `CategoryPriorCalculator` can actually load priors
- Check if priors exist in database
- Add logging to show when priors are found vs. not found

**Fix**: If priors don't exist, strategy should still try to find edge using other methods.

---

## 🟢 Recommended Fix Priority

### Priority 1 (Immediate):
1. ✅ **Add fallback edge detection** when `estimated_prob = market_price`
   - Use price extremes to find edge
   - Add small perturbation for testing
   - Use shorter lookback periods

2. ✅ **Reduce OHLCV data requirements**
   - Accept 5+ bars instead of 20
   - Use available data even if sparse

3. ✅ **Verify Category Prior Calculator initialization**
   - Check if it's initialized
   - Add fallback if not available

### Priority 2 (Next):
4. **Add more aggressive probability estimation**
   - Use mean reversion assumptions
   - Use category priors even if sparse
   - Use momentum even with limited data

5. **Investigate other strategies**
   - Run diagnostic on `TimeDecayStrategy`
   - Run diagnostic on `OrderFlowStrategy`

### Priority 3 (Later):
6. **Improve feature extraction error handling**
7. **Add category prior loading verification**

---

## Quick Test Fix (Temporary)

To validate the pipeline works, you could temporarily add a small edge:

```python
# In _estimate_true_probability, after defaulting to current_price:
if estimated_prob == current_price:
    # TEMPORARY: Add small edge for testing
    # This validates the pipeline works
    estimated_prob = current_price * 1.01  # 1% edge
    logger.warning("using_test_edge", market_id=market.id)
```

**Note**: This is only for testing. Remove after validating pipeline.

---

## Next Steps

1. **Fix `_estimate_true_probability()`** to be more aggressive in finding edge
2. **Reduce data requirements** (accept 5+ bars instead of 20)
3. **Verify category prior calculator** is initialized
4. **Test with diagnostic script** to verify fixes work
5. **Run monitoring** to see if signals are generated
