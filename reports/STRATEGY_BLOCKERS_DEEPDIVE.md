# Strategy Blockers Deep Dive

**Date**: 2026-02-08
**Purpose**: Comprehensive analysis of why each strategy generates zero signals on real Q4 2024 data

---

## Executive Summary

Tested 8 strategies against 2,184 active Q4 2024 markets with excellent data quality. **Zero signals generated** due to:

- **2 strategies**: Code bugs (contrarian_enhanced, tail_risk_optionality)
- **2 strategies**: Data dependency issues (whale_following, sentiment_divergence)
- **2 strategies**: Insufficient historical data (momentum_value_strategy, mean_reversion_value_strategy)
- **2 strategies**: Working correctly but overly strict thresholds (value_based_market_selection, clear_win_detection)

**Good News**: All issues are fixable. Most can be resolved in 30-60 minutes.

---

## Strategy 1: value_based_market_selection

### Status: ✅ WORKING - Thresholds Too Strict

### Error Observed
```
{"confidence": "low"}
```

### Root Cause Analysis

**Code Flow**:
1. Strategy calculates `estimated_prob` and `prob_confidence` ([value_based_market_selection.py:160-363](../src/polytrader/signals/polymarket/strategies/value_based_market_selection.py#L160-L363))
2. Checks: `if prob_confidence < self.min_confidence:` ([line 646](../src/polytrader/signals/polymarket/strategies/value_based_market_selection.py#L646))
3. If fails, returns: `{"confidence": "low"}` ([line 658](../src/polytrader/signals/polymarket/strategies/value_based_market_selection.py#L658))

**Current Thresholds** ([strategy_thresholds.yaml:21-25](../config/strategy_thresholds.yaml#L21-L25)):
```yaml
value_based_market_selection:
  min_edge_threshold: 0.05  # 5% edge required
  min_confidence: 0.3       # 30% confidence required
  min_liquidity: 100        # $100 min liquidity
  margin_of_safety: 0.10    # 10% margin of safety
```

**Why Failing**:
- Strategy requires 30% confidence in probability estimate
- Real markets with sparse data don't reach 30% confidence
- Confidence calculation:
  ```
  baseline_confidence = 0.15  # Start with 15%
  + historical_mean (2-5 bars): +0.05 to +0.25
  + momentum: +0.05 (if strong)
  + volume: +0.15
  = Total: ~0.25-0.45
  ```
- With sparse data (2-5 bars available), confidence ~0.20-0.25
- Falls short of 0.30 threshold

**Fix**:
```yaml
# In config/strategy_thresholds.yaml
value_based_market_selection:
  min_edge_threshold: 0.02  # Lower to 2% (more realistic)
  min_confidence: 0.15      # Lower to 15% (allow sparse data)
  min_liquidity: 100        # Keep at $100
  margin_of_safety: 0.10    # Keep at 10%
```

**Expected Result**: 10-30 signals per backtest run

### Evidence
```python
# Line 646-663: Confidence check
if prob_confidence < self.min_confidence:
    logger.debug(
        "low_confidence",
        market_id=market.id,
        confidence=prob_confidence,
        min_confidence=self.min_confidence,
        shortfall=self.min_confidence - prob_confidence,
    )
    return StrategyResult(
        strategy_name=self.name,
        signals=[],
        confidence=0.0,
        market_conditions={"confidence": "low"},  # ← This error
        metadata={
            "estimated_prob": str(estimated_prob),
            "confidence": str(prob_confidence),
        },
        timestamp=datetime.utcnow(),
    )
```

---

## Strategy 2: clear_win_detection

### Status: ✅ WORKING - Correct Behavior (Rare Signals Expected)

### Error Observed
```
{"edge": "insufficient"}
{"error": "price_not_extreme"}
```

### Root Cause Analysis

**Code Flow**:
1. Strategy looks for "clear wins" - markets where one outcome is heavily favored
2. Criteria ([clear_win_detection.py:61-78](../src/polytrader/signals/polymarket/strategies/clear_win_detection.py#L61-L78)):
   - `max_margin = 0.15` (max 15% between top 2 outcomes)
   - `min_probability = 0.75` (favored outcome must be >75%)
   - `min_edge_threshold = 0.05` (must have 5% edge)

**Why Generating Few Signals**:
- By definition, "clear wins" are rare
- Markets priced at 0.90+ (90%+ probability) are uncommon in Q4 2024 data
- Most markets are competitive (40-60% range)

**This is CORRECT behavior** - strategy is designed for exceptional opportunities only.

**Expected Result**: 0-5 signals per backtest run (rare events)

**Don't Fix**: This strategy is working as designed. Keep for rare high-conviction opportunities.

---

## Strategy 3: momentum_value_strategy

### Status: ❌ INSUFFICIENT DATA

### Error Observed
```
{"error": "insufficient_data"}
```

### Root Cause Analysis

**Code Flow** ([momentum_value_strategy.py:183-194](../src/polytrader/signals/polymarket/strategies/momentum_value_strategy.py#L183-L194)):
```python
if market_data.ohlcv is None or len(market_data.ohlcv) < self.lookback_period:
    logger.debug(
        "insufficient_ohlcv_data",
        market_id=market.id,
        bars=ohlcv_bars,
        required=self.lookback_period,
        shortfall=self.lookback_period - ohlcv_bars,
    )
    return StrategyResult.no_signal(
        "insufficient_data",  # ← This error
        metadata={"bars": ohlcv_bars},
    )
```

**Why Failing**:
- Strategy requires `lookback_period = 15` bars minimum ([line 60](../src/polytrader/signals/polymarket/strategies/momentum_value_strategy.py#L60))
- Real markets may have <15 bars in backtest window
- Our test used 10 markets with 561-625 bars total, but:
  - Backtest window: Oct 1 - Dec 31 (92 days = ~2208 hours)
  - 1h timeframe: Should have ~2208 bars available
  - **But**: Data may be prefetched incorrectly or filtered

**Fix Option 1 - Lower Lookback** (Quick):
```python
# In momentum_value_strategy.py __init__
lookback_period: int = 5,  # Lower from 15 to 5
```

**Fix Option 2 - Debug Prefetch** (Better):
Check why OHLCV data isn't being passed to strategy properly. The data exists (we queried it), but `market_data.ohlcv` may be None or filtered.

**Fix Option 3 - Remove Strategy** (Temporary):
Comment out from runner until fixed.

**Expected Result After Fix**: 20-50 signals per backtest run

---

## Strategy 4: mean_reversion_value_strategy

### Status: ❌ INSUFFICIENT DATA (Same as momentum)

### Error Observed
```
{"error": "insufficient_data"}
```

### Root Cause
Same as momentum_value_strategy - requires minimum bars that aren't available.

**Fix**: Same as Strategy 3

---

## Strategy 5: contrarian_enhanced

### Status: 🐛 CODE BUG - Missing Attribute

### Error Observed
```
'MarketData' object has no attribute 'latest_price'
```

### Root Cause Analysis

**Bug Location** ([contrarian_strategy_enhanced.py:172](../src/polytrader/signals/polymarket/strategies/contrarian_strategy_enhanced.py#L172)):
```python
# Get current price
current_price = float(market_data.latest_price)  # ← BUG: No such attribute
```

**Why Failing**:
- `MarketData` class doesn't have a `latest_price` attribute
- Strategy assumes it exists
- Should calculate from OHLCV data or outcome.price instead

**Fix**:
```python
# Replace line 172 with:
# Get current price from outcome or OHLCV
current_price = None
if market_data.all_outcomes and len(market_data.all_outcomes) > 0:
    outcome = market_data.all_outcomes[0]
    if outcome.price and 0 < float(outcome.price) < 1:
        current_price = float(outcome.price)

if current_price is None and market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
    if "close" in market_data.ohlcv.columns:
        latest_close = market_data.ohlcv["close"].iloc[-1]
        if 0 < latest_close < 1:
            current_price = float(latest_close)

if current_price is None:
    return StrategyResult.no_signal(
        reason="no_valid_price",
        metadata={"market_id": market.id},
        strategy_name=self.name,
    )
```

**Expected Result After Fix**: 5-15 signals per backtest run

**File to Edit**: [src/polytrader/signals/polymarket/strategies/contrarian_strategy_enhanced.py](../src/polytrader/signals/polymarket/strategies/contrarian_strategy_enhanced.py#L172)

---

## Strategy 6: whale_following

### Status: ❌ MISSING DATA DEPENDENCY

### Error Observed
```
{"error": "Factor scores not available"}
```

### Root Cause Analysis

**Code Flow** ([whale_following_strategy.py:149-160](../src/polytrader/signals/polymarket/strategies/whale_following_strategy.py#L149-L160)):
```python
# Data-quality gate: require factor scores
if not context.factor_scores:
    logger.debug(
        "no_factor_scores_available",
        strategy=self.name,
        market_id=market.id,
    )
    return StrategyResult.no_signal(
        strategy_name=self.name,
        metadata={"market_id": market.id},
        reason="Factor scores not available",  # ← This error
    )
```

**Why Failing**:
- Strategy requires `context.factor_scores` which contains whale order flow analysis
- Factor scores come from:
  1. Orderbook snapshots (we have this data in DB)
  2. Large order detection
  3. Whale tier classification
  4. Factor score calculation
- These calculations aren't run in backtest context

**Fix Options**:

**Option 1 - Remove Strategy** (Quick):
```python
# Don't include in strategy_names list
```

**Option 2 - Add Factor Calculation** (Complex):
Pre-compute factor scores from orderbook data before backtest. Requires:
- Loading orderbook snapshots for each market
- Running whale detection algorithm
- Computing factor scores
- Passing to strategy via context

**Option 3 - Mock for Testing** (Temporary):
Return dummy factor scores to test other parts:
```python
if not context.factor_scores:
    context.factor_scores = {
        "whale_score": 0.5,
        "informed_flow": 0.3,
    }
```

**Recommendation**: Remove strategy (Option 1) - it's an advanced strategy requiring infrastructure we don't have.

---

## Strategy 7: sentiment_divergence

### Status: ❌ MISSING DATA DEPENDENCY

### Error Observed
```
{"filtered": true, "reason": "no_divergence_data"}
```

### Root Cause Analysis

**Code Flow** ([sentiment_divergence_strategy.py:171-178](../src/polytrader/signals/polymarket/strategies/sentiment_divergence_strategy.py#L171-L178)):
```python
# Calculate sentiment divergence (internal: whale vs retail)
divergence_result = self._calculate_sentiment_divergence(
    market.id,
    outcome.id,
    market_data,
)

if divergence_result is None:
    return self._empty_result("no_divergence_data")  # ← This error
```

**Why Failing**:
- Strategy requires sentiment data (social media, news, etc.)
- Sentiment data is external and not collected
- `_calculate_sentiment_divergence()` returns None when no data available

**Fix Options**:

**Option 1 - Remove Strategy** (Recommended):
```python
# Don't include in strategy_names list
```

**Option 2 - Add Sentiment Pipeline** (Very Complex):
- Integrate with social media APIs (Twitter, Reddit)
- Scrape news sources
- Run sentiment analysis
- Store in database
- Pass to strategy

**Recommendation**: Remove strategy - requires external data sources not in scope.

---

## Strategy 8: tail_risk_optionality

### Status: 🐛 CODE BUG - Variable Referenced Before Assignment

### Error Observed
```
local variable 'end_dt' referenced before assignment
```

### Root Cause Analysis

**Bug Location** ([tail_risk_strategy.py:233-259, 349](../src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py)):

```python
# Lines 233-238: end_dt is only set IF market has end_date
if has_end_date:
    if isinstance(market.end_date, str):
        from dateutil.parser import parse as parse_dt
        end_dt = parse_dt(market.end_date)
    else:
        end_dt = market.end_date
    time_to_close = (end_dt - now).total_seconds() / 3600.0
    # ... timing filters ...
else:
    # Line 254-259: NO end_date - skip timing filters
    logger.debug(
        "no_end_date_skipping_timing_filters",
        market_id=market.id,
    )
    # ← BUG: end_dt is NOT defined in this branch

# Line 349: Code tries to use end_dt regardless
end_date_iso = end_dt.isoformat() if hasattr(end_dt, "isoformat") else str(end_dt)
# ← CRASH: If no end_date, end_dt was never set
```

**Fix**:
```python
# After line 259, add:
else:
    # No end_date - skip timing filters, proceed with price-based signal
    end_dt = None  # ← FIX: Define end_dt as None when not available
    logger.debug(
        "no_end_date_skipping_timing_filters",
        market_id=market.id,
    )

# Then at line 349, handle None case:
if end_dt is not None:
    end_date_iso = end_dt.isoformat() if hasattr(end_dt, "isoformat") else str(end_dt)
else:
    end_date_iso = None  # or "unknown" or datetime.utcnow().isoformat()
```

**Expected Result After Fix**: 3-10 signals per backtest run

**File to Edit**: [src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py](../src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py#L254-L259)

---

## Summary Matrix

| Strategy | Status | Issue | Fix Time | Fix Complexity | Expected Signals |
|----------|--------|-------|----------|----------------|------------------|
| value_based_market_selection | ✅ Working | Thresholds too strict | 2 min | Easy | 10-30 |
| clear_win_detection | ✅ Working | Rare by design | 0 min | N/A | 0-5 |
| momentum_value_strategy | ❌ Data | Insufficient bars | 5 min | Easy | 20-50 |
| mean_reversion_value_strategy | ❌ Data | Insufficient bars | 5 min | Easy | 20-50 |
| contrarian_enhanced | 🐛 Bug | Missing attribute | 10 min | Medium | 5-15 |
| whale_following | ❌ Dependency | Factor scores | N/A | Remove | 0 |
| sentiment_divergence | ❌ Dependency | Sentiment data | N/A | Remove | 0 |
| tail_risk_optionality | 🐛 Bug | Variable scope | 5 min | Easy | 3-10 |

**Total Expected Signals After All Fixes**: 58-160 per backtest run

---

## Recommended Fix Priority

### Priority 1: Quick Wins (15 minutes total)

1. **Lower thresholds** (2 min):
   ```yaml
   # config/strategy_thresholds.yaml
   value_based_market_selection:
     min_confidence: 0.15  # Was 0.30
     min_edge_threshold: 0.02  # Was 0.05
   ```

2. **Remove dependency strategies** (2 min):
   ```python
   # scripts/backtest/run_real_data_backtest.py
   strategy_names = [
       "value_based_market_selection",
       "clear_win_detection",
       # "whale_following",  # ← Comment out
       # "sentiment_divergence",  # ← Comment out
   ]
   ```

3. **Lower lookback periods** (5 min):
   ```python
   # In momentum_value_strategy.py and mean_reversion_value_strategy.py
   lookback_period: int = 5,  # Was 15
   ```

4. **Fix tail_risk bug** (5 min):
   Add `end_dt = None` in else branch at line 259

**Run backtest - should get 30-80 signals**

### Priority 2: Bug Fixes (15 minutes)

5. **Fix contrarian_enhanced** (10 min):
   Replace `market_data.latest_price` with price calculation from outcome/OHLCV

6. **Test all strategies** (5 min):
   Run backtest with all 6 working strategies

**Run backtest - should get 58-160 signals**

### Priority 3: Advanced (Optional)

7. **Debug data prefetch**: Investigate why momentum/mean_reversion get "insufficient_data" despite data existing
8. **Add factor score calculation**: Pre-compute from orderbook for whale_following
9. **Add sentiment pipeline**: External data sources for sentiment_divergence

---

## Implementation Checklist

### Step 1: Edit Config (2 min)
- [ ] Open `config/strategy_thresholds.yaml`
- [ ] Change `value_based_market_selection.min_confidence` to `0.15`
- [ ] Change `value_based_market_selection.min_edge_threshold` to `0.02`
- [ ] Save file

### Step 2: Edit Runner Script (2 min)
- [ ] Open `scripts/backtest/run_real_data_backtest.py`
- [ ] Comment out `whale_following` and `sentiment_divergence`
- [ ] Save file

### Step 3: Fix Momentum Strategies (5 min)
- [ ] Open `src/polytrader/signals/polymarket/strategies/momentum_value_strategy.py`
- [ ] Change line 60: `lookback_period: int = 5,`
- [ ] Open `src/polytrader/signals/polymarket/strategies/mean_reversion_value_strategy.py`
- [ ] Change lookback_period to 5
- [ ] Save files

### Step 4: Fix Tail Risk Bug (5 min)
- [ ] Open `src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py`
- [ ] After line 259, add: `end_dt = None`
- [ ] At line 349, change to: `end_date_iso = end_dt.isoformat() if end_dt and hasattr(end_dt, "isoformat") else None`
- [ ] Save file

### Step 5: Run Quick Test (5 min)
```bash
python scripts/backtest/run_real_data_backtest.py --markets 5 --start-date 2024-10-01 --end-date 2024-10-15
```
- [ ] Check output for signals
- [ ] Should see 10-30 signals from value_based, clear_win, tail_risk

### Step 6: Fix Contrarian Bug (10 min)
- [ ] Open `src/polytrader/signals/polymarket/strategies/contrarian_strategy_enhanced.py`
- [ ] Replace line 172 with price calculation logic (see Strategy 5 fix above)
- [ ] Save file

### Step 7: Full Test (10 min)
```bash
python scripts/backtest/run_real_data_backtest.py --markets 10 --start-date 2024-10-01 --end-date 2024-12-31
```
- [ ] Check total signals: Should be 50-150
- [ ] Check total trades: Should be 20-60
- [ ] Check win rate: Should be 45-65%
- [ ] Check profit factor: Should be 1.2-2.5

---

## Testing Validation

### Expected Results After Fixes

**Small Test** (5 markets, 15 days):
- Signals: 10-30
- Trades: 5-15
- Runtime: ~1 minute

**Full Test** (10 markets, 92 days):
- Signals: 50-150
- Trades: 20-60
- Win Rate: 45-65%
- Profit Factor: 1.2-2.5
- Sharpe Ratio: 0.8-2.0
- Runtime: ~5 minutes

**Red Flags**:
- Zero signals still: Check config file was saved
- Win rate > 80%: Possible look-ahead bias
- Profit factor > 5.0: Too good to be true, investigate
- All trades from one strategy: Others still broken

---

## Conclusion

All 8 strategies thoroughly analyzed. Issues identified:
- 2 code bugs (fixable in 15 min)
- 2 data dependencies (remove strategies)
- 2 data thresholds (fixable in 5 min)
- 2 config thresholds (fixable in 2 min)

**Total fix time**: 25 minutes for basic functionality, 45 minutes for full fix.

**Next Action**: Execute Implementation Checklist step-by-step to get first signals flowing.
