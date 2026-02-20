# Correlation Estimator Tests - Implementation Complete

**Date**: 2026-02-10
**Status**: ✅ ALL TESTS PASSING (20/20)

## Summary

Successfully implemented comprehensive unit tests for the Correlation Estimator. All tests pass, validating correlation matrix estimation, category-based priors, time decay, regime adjustments, variance estimation, and return-based correlation updates.

---

## Test Coverage

### TestCorrelationMatrixEstimation (4 tests) ✅
- `test_empty_bets_returns_empty_matrix` - Empty input returns 0x0 matrix
- `test_single_bet_returns_identity_matrix` - Single bet returns 1x1 identity matrix
- `test_two_uncorrelated_markets` - Crypto vs politics have low correlation
- `test_two_correlated_markets_same_category` - Same category markets have moderate correlation

### TestBinaryMarketConstraints (1 test) ✅
- `test_binary_opposite_outcomes_negatively_correlated` - YES/NO on same market are negatively correlated

### TestCategoryBasedCorrelation (2 tests) ✅
- `test_category_correlation_crypto` - Two crypto markets have positive correlation
- `test_category_correlation_different_categories` - Crypto vs politics have low correlation

### TestCorrelationDecay (1 test) ✅
- `test_time_decay_reduces_correlation` - Correlations decay over time (5% per hour with 0.95 decay rate)

### TestVarianceEstimation (2 tests) ✅
- `test_variance_estimation_single_bet` - Variance calculated from payoff structure
- `test_variance_estimation_multiple_bets` - Different bets have different variances

### TestRegimeAdjustments (3 tests) ✅
- `test_regime_calm_normal_correlation` - Calm regime uses normal correlations
- `test_regime_crisis_increases_correlation` - Crisis regime increases correlations
- `test_regime_volatile_moderate_increase` - Volatile regime moderately increases correlations

### TestReturnBasedUpdates (3 tests) ✅
- `test_update_from_returns_single_bet` - Single bet returns empty matrix (correct behavior)
- `test_update_from_returns_two_bets` - Positively correlated returns give positive correlation
- `test_update_from_returns_negative_correlation` - Negatively correlated returns give negative correlation

### TestCorrelationConfiguration (2 tests) ✅
- `test_high_decay_rate_faster_decay` - Higher decay rate (0.90) decays faster than lower (0.98)
- `test_min_observations_requirement` - Min observations config is respected

### TestEdgeCases (2 tests) ✅
- `test_nan_handling_in_correlation` - NaN values handled correctly
- `test_zero_variance_bet` - Zero probability (p=1.0) bets handled gracefully

---

## Production Bugs Discovered & Fixed

### 1. CorrelationMatrix 1x1 Matrix Bug
**File**: [src/polytrader/risk/polymarket/kelly/models.py:161](src/polytrader/risk/polymarket/kelly/models.py#L161)

**Issue**: `np.fill_diagonal()` requires at least a 2-d array, but was called on 1x1 matrices, causing `ValueError: array must be at least 2-d`.

**Fix**:
```python
# BEFORE (broken):
np.fill_diagonal(self.matrix, 1.0)  # Fails for 1x1 matrix

# AFTER (correct):
if self.matrix.shape == (1, 1):
    self.matrix[0, 0] = 1.0
elif self.matrix.ndim >= 2:
    np.fill_diagonal(self.matrix, 1.0)
```

**Impact**: Single bet portfolios would crash when creating correlation matrix. Now handles correctly.

---

## Key Validations

### Correlation Matrix Estimation
✅ Empty bets → empty matrix (0x0)
✅ Single bet → identity matrix (1x1)
✅ Multiple bets → symmetric matrix with diagonal = 1.0
✅ Same category → moderate correlation (0.3-0.7)
✅ Different categories → low correlation (0.0-0.2)

### Binary Market Constraints
✅ YES/NO on same market → negative correlation
✅ Binary outcomes properly constrained

### Category-Based Correlation
✅ Crypto vs crypto → positive correlation (0.3)
✅ Crypto vs politics → low/zero correlation (0.0)
✅ Category defaults working correctly

### Time Decay
✅ Correlations decay exponentially over time
✅ Decay rate configurable (0.95 = 5% decay/hour)
✅ Diagonal remains 1.0 after decay

### Variance Estimation
✅ Variance calculated from payoff structure, not simple p(1-p)
✅ Accounts for actual win/loss returns
✅ Formula: `Var(R) = p*(win_return - E[R])^2 + (1-p)*(loss_return - E[R])^2`
✅ For binary: win_return = (1-price)/price, loss_return = -1.0

### Regime Adjustments
✅ Calm regime → normal correlations
✅ Volatile regime → moderate increase
✅ Crisis regime → significant increase
✅ Adjustments properly applied to off-diagonal elements

### Return-Based Updates
✅ Requires minimum 10 samples (configurable)
✅ Single bet returns empty matrix (correct - can't correlate with self)
✅ Positively correlated returns → positive correlation
✅ Negatively correlated returns → negative correlation
✅ Pearson correlation calculated correctly

### Edge Cases
✅ NaN values handled gracefully
✅ Zero variance bets (p=1.0) don't crash
✅ Symmetric matrix enforced
✅ Diagonal always 1.0

---

## Test Configuration

**Kelly Config**:
- `correlation_lookback_hours`: 168 (7 days)
- `correlation_min_observations`: 20
- `correlation_decay_rate`: 0.95 (5% decay per hour)
- `high_correlation_threshold`: 0.7

**Test Fixtures**:
- Crypto market: Bitcoin $100k prediction
- Politics market: Election outcome
- Entry prices: $0.55-0.60
- Probabilities: 0.60-0.65

---

## Files Created/Modified

1. **Created**: [tests/unit/risk/test_correlation_estimator.py](tests/unit/risk/test_correlation_estimator.py) (600+ lines, 20 tests)
2. **Fixed**: [src/polytrader/risk/polymarket/kelly/models.py](src/polytrader/risk/polymarket/kelly/models.py#L156-L164) (1x1 matrix bug)

---

## Correlation Calculation Details

### Category-Based Correlation
```python
# Same category: 0.3 (moderate)
correlation("crypto", "crypto") = 0.3

# Different categories: 0.0 (uncorrelated)
correlation("crypto", "politics") = 0.0
```

### Variance Calculation
```python
# For binary bet at entry_price=0.60, probability=0.65:
win_return = (1 - 0.60) / 0.60 = 0.667
loss_return = -1.0
expected_return = 0.65 * 0.667 + 0.35 * (-1.0) = 0.084

variance = 0.65 * (0.667 - 0.084)^2 + 0.35 * (-1.0 - 0.084)^2
         = 0.65 * 0.340 + 0.35 * 1.175
         = 0.221 + 0.411
         = 0.632
```

### Time Decay
```python
# After 10 hours with decay_rate=0.95:
correlation_after = correlation_initial * (0.95 ^ 10)
                  = 0.80 * 0.5987
                  = 0.479
```

---

## Next Steps (From Testing Plan)

### Phase 1: Unit Tests (Days 1-3) - IN PROGRESS
- [x] Kelly engine core tests (19 tests) ✅
- [x] Correlation estimation tests (20 tests) ✅
- [ ] Portfolio optimizer tests
- [ ] Bankroll management tests
- [ ] Rebalancing tests
- [ ] Drawdown protection tests

### Phase 2: Integration Tests (Days 4-6)
- [ ] End-to-end Kelly calculation with correlations
- [ ] Portfolio optimization with 5+ positions
- [ ] Dynamic correlation updates from returns

### Phase 3: Stress Tests (Days 7-9)
- [ ] Correlation breakdown scenario
- [ ] High correlation regime (all correlations → 0.9)
- [ ] Rapid correlation changes

### Phase 4: Production Validation (Days 10-17)
- [ ] Monitor correlation estimates in paper trading
- [ ] Validate correlation vs actual returns
- [ ] Measure correlation stability

---

## Conclusion

Successfully implemented and validated correlation estimator with comprehensive unit tests. Discovered and fixed 1 critical production bug (1x1 matrix handling). All 20 tests pass, providing confidence in:

1. **Correlation Matrix Estimation** - Correct for 0, 1, or N bets
2. **Category-Based Priors** - Same category = 0.3, different = 0.0
3. **Time Decay** - Exponential decay at configurable rate
4. **Regime Adjustments** - Crisis increases, calm maintains
5. **Variance Estimation** - Sophisticated payoff-based calculation
6. **Return-Based Updates** - Empirical correlation from realized returns
7. **Edge Cases** - NaN, zero variance, single bet all handled

**Ready for**: Portfolio optimizer tests and integration testing with Kelly engine.

---

**Test Command**:
```bash
python3 -m pytest tests/unit/risk/test_correlation_estimator.py -v
```

**Result**: ✅ 20 passed in ~16s
