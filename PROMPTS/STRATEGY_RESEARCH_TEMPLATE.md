# Strategy Research Template

Use this template to document your findings.

## Strategy: [STRATEGY_NAME]

### 1. Data Requirements Analysis

**Required Data:**
- [ ] OHLCV bars (minimum: ___ bars)
- [ ] Orderbook snapshots
- [ ] Features (momentum, volume trends, etc.)
- [ ] Category priors
- [ ] Other: ___

**Data Availability Check:**
```python
# Test with 20 markets
markets_with_ohlcv = 0
markets_with_orderbook = 0
markets_with_features = 0

for market in test_markets:
    market_data = signal_engine._load_market_data(market)
    if market_data.ohlcv_bars and len(market_data.ohlcv_bars) >= 5:
        markets_with_ohlcv += 1
    # ... check other data
```

**Results:**
- Markets with OHLCV: ___ / 20
- Markets with orderbook: ___ / 20
- Markets with features: ___ / 20

---

### 2. Internal Logic & Blocking Conditions

**All Checks Performed:**
1. [ ] Check 1: ___
2. [ ] Check 2: ___
3. [ ] Check 3: ___
...

**Blocking Conditions Identified:**
- Condition 1: ___ (blocks ___% of markets)
- Condition 2: ___ (blocks ___% of markets)
- Condition 3: ___ (blocks ___% of markets)

**Logging Added:**
- [ ] Log at each decision point
- [ ] Log why markets are rejected
- [ ] Log data availability
- [ ] Log threshold comparisons

---

### 3. Threshold Configuration

**Uses Config File:** [ ] Yes [ ] No

**Configurable Thresholds:**
- `min_edge_threshold`: ___ (from config: ___)
- `min_confidence`: ___ (from config: ___)
- `min_liquidity`: ___ (from config: ___)
- Other: ___

**Hardcoded Thresholds (not configurable):**
- Threshold 1: ___
- Threshold 2: ___

---

### 4. Market Conditions

**Required Conditions:**
- Condition 1: ___
- Condition 2: ___
- Condition 3: ___

**Market Match Rate:**
- Markets matching conditions: ___ / 20 (___%)

---

### 5. Implementation Issues

**Bugs Found:**
- Bug 1: ___
- Bug 2: ___

**Error Handling:**
- [ ] Exceptions caught and logged
- [ ] No silent failures
- [ ] Errors don't block signal generation

---

## Diagnostic Results

**Test Markets:** 20
**Markets Analyzed:** ___
**Signals Generated:** ___
**Blocking Reasons:**
- Reason 1: ___ markets
- Reason 2: ___ markets
- Reason 3: ___ markets

---

## Fixes Applied

1. Fix 1: ___
2. Fix 2: ___
3. Fix 3: ___

---

## Re-test Results

**After Fixes:**
- Signals Generated: ___
- Markets Analyzed: ___
- Success Rate: ___%

---

## Recommendations

1. Recommendation 1
2. Recommendation 2
3. Recommendation 3
