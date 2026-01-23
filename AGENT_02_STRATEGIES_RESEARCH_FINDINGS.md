# Agent 02 (Sentiment Trader) Strategies - Research Findings

**Date:** January 23, 2026  
**Agent:** Agent 02 - Sentiment Trader  
**Status:** ⚠️ **MIXED RESULTS - 1 WORKING, 3 BLOCKED BY DATA REQUIREMENTS**

---

## Executive Summary

Diagnostic testing of all 4 Agent 02 strategies revealed:

- ✅ **1 strategy working:** `contrarian_reversal` (7 signals from 10 markets)
- ❌ **3 strategies blocked:** All require data that isn't being provided:
  - `sentiment_divergence`: Requires sentiment divergence data
  - `sentiment_mean_reversion`: Needs more data or different conditions
  - `volatility_sentiment`: Requires orderbook data

**Root Cause:** Strategies require external data (sentiment, orderbook) that isn't being populated in `MarketData.external_data` or `MarketData.orderbook`.

---

## Diagnostic Results Summary

### Test Configuration
- **Markets Tested:** 10 open markets with OHLCV data
- **Thresholds:** Permissive mode (lowered thresholds for testing)
- **Data Availability:** 10/10 markets had sufficient OHLCV data

### Results by Strategy

| Strategy | Signals Generated | Status | Main Blocker |
|----------|------------------|--------|--------------|
| **contrarian_reversal** | 7/10 (70%) | ✅ **WORKING** | Invalid prices (3 markets) |
| **sentiment_divergence** | 0/10 (0%) | ❌ **BLOCKED** | Missing sentiment data |
| **sentiment_mean_reversion** | 0/10 (0%) | ❌ **BLOCKED** | Price within bands / insufficient data |
| **volatility_sentiment** | 0/10 (0%) | ❌ **BLOCKED** | Missing orderbook data |

---

## Detailed Findings by Strategy

### 1. ✅ contrarian_reversal (WORKING)

**Status:** ✅ **FULLY FUNCTIONAL**

**Results:**
- **Signals Generated:** 7/10 markets (70%)
- **Blocking Reasons:** Only invalid prices (3 markets with 0.0000)

**Strategy Logic:**
- Identifies price extremes (≥70% or ≤30% in permissive mode)
- Calculates RSI for confirmation (optional in permissive mode)
- Trades against extremes (contrarian approach)

**Data Requirements:**
- ✅ OHLCV data (available)
- ✅ Outcomes (available)
- ✅ Price data (available, except 3 invalid prices)

**Blocking Conditions:**
1. No outcomes → Returns early
2. Insufficient liquidity → All passed
3. No OHLCV data → All passed
4. Price not extreme → Some markets filtered (expected)
5. RSI confirmation failed → Not required in permissive mode

**Conclusion:** Strategy is working correctly. The 3 markets with invalid prices (0.0000) are data quality issues, not strategy issues.

---

### 2. ❌ sentiment_divergence (BLOCKED)

**Status:** ❌ **BLOCKED BY MISSING DATA**

**Results:**
- **Signals Generated:** 0/10 markets (0%)
- **Blocking Reason:** `no_divergence_data` (7 markets)

**Root Cause:**
The strategy requires `market_data.external_data` containing sentiment divergence data, but this is not being provided.

**Code Location:** `src/polytrader/signals/polymarket/strategies/sentiment_divergence_strategy.py:239-244`

```python
if not market_data.external_data:
    logger.debug("no_external_data_for_sentiment", market_id=market_id)
    return None

sentiment_data = market_data.external_data.get("sentiment_divergence")
if sentiment_data:
    # Use pre-calculated divergence
    ...
return None  # No sentiment data available
```

**Data Requirements:**
- ✅ OHLCV data (available)
- ✅ Outcomes (available)
- ❌ **Sentiment divergence data** (NOT AVAILABLE)
  - Required: `market_data.external_data["sentiment_divergence"]`
  - Should contain: `divergence`, `confidence`, `whale_flow`, `retail_flow`, etc.

**Blocking Conditions:**
1. No outcomes → Returns early
2. Insufficient liquidity → All passed
3. **No divergence data** → **BLOCKS ALL MARKETS** (7 markets)
4. Divergence below threshold → Would block if data existed
5. Confidence below threshold → Would block if data existed

**Fix Required:**
- Populate `market_data.external_data["sentiment_divergence"]` with calculated divergence data
- Or implement fallback logic to calculate divergence from available data (OHLCV, orderbook)

---

### 3. ❌ sentiment_mean_reversion (BLOCKED)

**Status:** ❌ **BLOCKED BY CONDITIONS**

**Results:**
- **Signals Generated:** 0/10 markets (0%)
- **Blocking Reasons:** 
  - `price_within_bands` (most markets)
  - `insufficient_data` (some markets)

**Root Cause:**
The strategy uses Bollinger Bands to identify mean reversion opportunities. Prices need to be outside the bands (oversold/overbought), but most markets are within normal ranges.

**Data Requirements:**
- ✅ OHLCV data (available)
- ✅ Outcomes (available)
- ⚠️ **Sufficient price history** (may need more bars)
- ⚠️ **Sentiment divergence data** (optional, but may improve signals)

**Blocking Conditions:**
1. No outcomes → Returns early
2. Insufficient liquidity → All passed
3. No OHLCV data → All passed
4. **Price within Bollinger Bands** → **BLOCKS MOST MARKETS**
5. **Insufficient data** → Some markets need more bars

**Fix Options:**
1. **Lower Bollinger Band thresholds** (more permissive std_dev multiplier)
2. **Add fallback logic** when sentiment data unavailable
3. **Test with more markets** to find ones outside bands

---

### 4. ❌ volatility_sentiment (BLOCKED)

**Status:** ❌ **BLOCKED BY MISSING DATA**

**Results:**
- **Signals Generated:** 0/10 markets (0%)
- **Blocking Reason:** `no_orderbook_data` (7 markets)

**Root Cause:**
The strategy requires orderbook data to calculate volatility mispricing, but `market_data.orderbook` is not being provided.

**Data Requirements:**
- ✅ OHLCV data (available)
- ✅ Outcomes (available)
- ❌ **Orderbook data** (NOT AVAILABLE)
  - Required: `market_data.orderbook`
  - Needed for: Spread analysis, volatility calculation

**Blocking Conditions:**
1. No outcomes → Returns early
2. Insufficient liquidity → All passed
3. **No orderbook data** → **BLOCKS ALL MARKETS** (7 markets)
4. Volatility not mispriced → Would block if orderbook existed

**Fix Required:**
- Populate `market_data.orderbook` with orderbook snapshots
- Or implement fallback logic using OHLCV data to estimate volatility

---

## Data Requirements Analysis

### Available Data ✅
- **OHLCV Bars:** Available (10+ bars per market)
- **Outcomes:** Available (all markets have outcomes)
- **Market Liquidity:** Available (all markets have liquidity data)
- **Price Data:** Mostly available (3 markets have invalid 0.0000 prices)

### Missing Data ❌
1. **Sentiment Divergence Data**
   - Required by: `sentiment_divergence`
   - Location: `market_data.external_data["sentiment_divergence"]`
   - Contains: `divergence`, `confidence`, `whale_flow`, `retail_flow`

2. **Orderbook Data**
   - Required by: `volatility_sentiment`
   - Location: `market_data.orderbook`
   - Contains: Orderbook snapshots with bid/ask data

3. **External Sentiment Data** (Optional)
   - Used by: `sentiment_divergence`, `contrarian_reversal`
   - Location: `market_data.external_data["external_sentiment"]`
   - Contains: News/social media sentiment scores

---

## Blocking Conditions Summary

### Common Blocking Reasons (All Strategies)

1. **Invalid Price** (3 markets - 30%)
   - **Issue:** Outcome prices are 0.0000
   - **Impact:** Affects all strategies
   - **Fix:** Data quality issue - filter at ingestion level

2. **No Outcomes** (0 markets)
   - **Status:** Not an issue (all markets have outcomes)

3. **Insufficient Liquidity** (0 markets)
   - **Status:** Not an issue (all markets pass $500 threshold)

### Strategy-Specific Blocking Reasons

1. **sentiment_divergence: `no_divergence_data`** (7 markets - 70%)
   - **Fix:** Populate `market_data.external_data["sentiment_divergence"]`

2. **sentiment_mean_reversion: `price_within_bands`** (Most markets)
   - **Fix:** Lower thresholds or test with more markets

3. **volatility_sentiment: `no_orderbook_data`** (7 markets - 70%)
   - **Fix:** Populate `market_data.orderbook`

---

## Recommendations for Fixes

### Priority 1: Fix sentiment_divergence Strategy

**Issue:** Requires sentiment divergence data that isn't being provided.

**Options:**
1. **Populate external_data** (Recommended)
   - Calculate sentiment divergence from available data (OHLCV, orderbook if available)
   - Store in `market_data.external_data["sentiment_divergence"]`

2. **Add fallback logic** (Alternative)
   - Modify strategy to calculate divergence from OHLCV/orderbook if external_data unavailable
   - Use orderbook imbalance as proxy for whale/retail divergence

**Files to Modify:**
- `src/polytrader/signals/polymarket/strategies/sentiment_divergence_strategy.py`
- Data pipeline that populates `MarketData.external_data`

### Priority 2: Fix volatility_sentiment Strategy

**Issue:** Requires orderbook data that isn't being provided.

**Options:**
1. **Populate orderbook** (Recommended)
   - Fetch orderbook snapshots from database/API
   - Store in `market_data.orderbook`

2. **Add fallback logic** (Alternative)
   - Use OHLCV data to estimate volatility
   - Use price spread as proxy for orderbook spread

**Files to Modify:**
- `src/polytrader/signals/polymarket/strategies/volatility_sentiment_strategy.py`
- Data pipeline that populates `MarketData.orderbook`

### Priority 3: Tune sentiment_mean_reversion Strategy

**Issue:** Most markets are within Bollinger Bands (normal conditions).

**Options:**
1. **Lower thresholds** (Quick fix)
   - Reduce std_dev multiplier (e.g., from 2.0 to 1.5)
   - More permissive mean reversion detection

2. **Test with more markets** (Validation)
   - Test with 50-100 markets to find ones outside bands
   - May be working correctly, just need more opportunities

3. **Add sentiment confirmation** (Enhancement)
   - Use sentiment divergence to boost confidence
   - Trade when both price and sentiment suggest reversion

**Files to Modify:**
- `src/polytrader/signals/polymarket/strategies/sentiment_mean_reversion_strategy.py`

### Priority 4: Data Quality Fix

**Issue:** 3 markets have invalid prices (0.0000).

**Fix:**
- Filter markets with invalid prices at data ingestion level
- Add validation before strategy analysis

---

## Implementation Plan

### Phase 1: Quick Wins (30 minutes)
1. ✅ **contrarian_reversal** - Already working, no changes needed
2. ⏳ **sentiment_mean_reversion** - Lower Bollinger Band thresholds
3. ⏳ **Data quality** - Filter invalid prices

### Phase 2: Data Integration (2-3 hours)
1. ⏳ **sentiment_divergence** - Populate external_data or add fallback
2. ⏳ **volatility_sentiment** - Populate orderbook or add fallback

### Phase 3: Testing & Validation (1 hour)
1. ⏳ Re-run diagnostics on all strategies
2. ⏳ Test with larger sample (50-100 markets)
3. ⏳ Verify signal generation rates

---

## Success Criteria

After fixes, strategies should:
- ✅ **sentiment_divergence:** Generate at least 1-2 signals from 20 markets
- ✅ **sentiment_mean_reversion:** Generate at least 2-3 signals from 20 markets
- ✅ **volatility_sentiment:** Generate at least 1-2 signals from 20 markets
- ✅ **contrarian_reversal:** Continue generating 5-7 signals from 10 markets

---

## Conclusion

**Current Status:**
- ✅ 1 strategy fully working (`contrarian_reversal`)
- ❌ 3 strategies blocked by missing data or restrictive conditions

**Main Issues:**
1. Missing sentiment divergence data
2. Missing orderbook data
3. Restrictive Bollinger Band thresholds

**Next Steps:**
1. Implement data population for sentiment and orderbook
2. Add fallback logic for strategies when data unavailable
3. Tune thresholds for better signal generation

---

**Report Generated:** January 23, 2026  
**Diagnostic Script:** `scripts/diagnose_agent_02_strategies.py`  
**Strategies Tested:** 4 Agent 02 strategies
