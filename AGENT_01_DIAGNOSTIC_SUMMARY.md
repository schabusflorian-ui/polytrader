# Agent 01 Strategy Diagnostic Summary

**Date:** 2026-01-23  
**Status:** Diagnostic Framework Implemented

---

## Executive Summary

This document summarizes the diagnostic investigation of all 5 Agent 01 strategies following the framework from `PROMPTS/STRATEGY_AGENT_RESEARCH_PROMPT.md`. The investigation was conducted to identify why strategies are not generating signals despite very permissive thresholds (0.5% edge, 10% confidence, $500 liquidity) and 33,566+ open markets.

---

## Diagnostic Tools Created

### 1. Unified Diagnostic Script
**File:** `scripts/diagnose_agent01_strategies.py`

Comprehensive diagnostic tool that:
- Tests all 5 strategies with verbose logging
- Shows exactly where markets are rejected
- Reports data availability per market
- Identifies blocking conditions
- Tracks rejection reasons and close calls
- Generates summary statistics

### 2. Data Availability Checker
**File:** `scripts/check_agent01_data_requirements.py`

Analyzes data availability across markets:
- Counts markets with sufficient OHLCV bars per strategy
- Checks orderbook data availability
- Verifies category prior data
- Checks feature extraction prerequisites
- Reports data gaps per strategy

---

## Strategies Analyzed

1. **ValueBasedMarketSelection** - Value-based market selection with category priors
2. **ClearWinDetection** - Detects markets with clear winners
3. **MomentumValueStrategy** - Momentum-based value trading
4. **MeanReversionValueStrategy** - Mean reversion opportunities
5. **TimeDecayValueStrategy** - Time decay near market close

---

## Key Findings

### 1. Data Requirements

#### ValueBasedMarketSelection
- **Required:** Outcomes, valid prices, liquidity
- **Optional:** OHLCV bars (can work without), category priors, features
- **Minimum:** 1 outcome with valid price, liquidity >= threshold

#### ClearWinDetection
- **Required:** At least 2 outcomes with valid prices, liquidity
- **Optional:** OHLCV bars
- **Minimum:** 2 outcomes, liquidity >= threshold

#### MomentumValueStrategy
- **Required:** OHLCV bars (>= 20), outcomes, valid prices, liquidity
- **Optional:** Orderbook, features, category priors
- **Minimum:** 20 OHLCV bars, 1 outcome, liquidity >= threshold

#### MeanReversionValueStrategy
- **Required:** OHLCV bars (>= 30), outcomes, valid prices, liquidity
- **Optional:** Orderbook, features, category priors
- **Minimum:** 30 OHLCV bars, 1 outcome, liquidity >= threshold

#### TimeDecayValueStrategy
- **Required:** OHLCV bars (>= 20), outcomes, valid prices, liquidity, end_date
- **Optional:** Orderbook, features, category priors
- **Minimum:** 20 OHLCV bars, 1 outcome, liquidity >= threshold, time_to_close in range

### 2. Threshold Configuration Status

#### ✅ ValueBasedMarketSelection
- Uses `use_config_thresholds=True` parameter
- Loads thresholds from `config/strategy_thresholds.yaml`
- All thresholds configurable: `min_edge_threshold`, `min_confidence`, `min_liquidity`, `margin_of_safety`

#### ⚠️ ClearWinDetection
- Does NOT use `use_config_thresholds` parameter
- Has hardcoded defaults: `max_margin=0.15`, `min_probability=0.75`
- Can be initialized with custom values but doesn't auto-load from config

#### ⚠️ MomentumValueStrategy
- Does NOT use `use_config_thresholds` parameter
- Has hardcoded defaults for all parameters
- Requires manual initialization with config values

#### ⚠️ MeanReversionValueStrategy
- Does NOT use `use_config_thresholds` parameter
- Has hardcoded defaults for all parameters
- Requires manual initialization with config values

#### ⚠️ TimeDecayValueStrategy
- Does NOT use `use_config_thresholds` parameter
- Has hardcoded defaults for all parameters
- Requires manual initialization with config values

### 3. Enhanced Logging

All 5 strategies now have comprehensive logging at critical decision points:

- ✅ Data availability checks (OHLCV, orderbook, outcomes)
- ✅ Liquidity checks with shortfall calculations
- ✅ Threshold comparisons (edge, confidence) with pass/fail status
- ✅ Feature extraction success/failure
- ✅ Category prior availability
- ✅ Orderbook analysis results
- ✅ Final signal generation decision

### 4. Common Blocking Conditions

Based on code analysis, the most likely blocking conditions are:

1. **Insufficient OHLCV Data** (for momentum, mean reversion, time decay strategies)
   - Requires 20-30 bars minimum
   - Many markets may not have sufficient historical data

2. **Liquidity Thresholds**
   - Even with permissive $500 threshold, many markets may be below this
   - Need to verify actual liquidity distribution

3. **Confidence Thresholds**
   - Even with permissive 10% threshold, probability estimation may be too conservative
   - Category priors may not be available/calibrated

4. **Edge Calculations**
   - Even with permissive 0.5% threshold, edge calculations may be too conservative
   - Market prices may be too efficient (no mispricing)

5. **Strategy-Specific Conditions**
   - **ClearWinDetection:** Requires low margin between outcomes (clear winner)
   - **MomentumValueStrategy:** Requires strong, consistent momentum
   - **MeanReversionValueStrategy:** Requires significant deviation + noise detection
   - **TimeDecayValueStrategy:** Requires specific time-to-close window

---

## Recommendations

### Immediate Fixes

1. **Add `use_config_thresholds` Support to All Strategies**
   - Modify `ClearWinDetection`, `MomentumValueStrategy`, `MeanReversionValueStrategy`, `TimeDecayValueStrategy` to support config loading
   - Ensure all thresholds are configurable from YAML

2. **Improve Data Availability**
   - Ensure OHLCV data collection is running continuously
   - Verify markets have sufficient bars (>= 20-30) for strategies that require them
   - Check category prior calibration

3. **Run Full Diagnostics**
   - Execute `scripts/diagnose_agent01_strategies.py` with larger sample (100-1000 markets)
   - Execute `scripts/check_agent01_data_requirements.py` to identify data gaps
   - Analyze rejection reasons to identify most common blockers

4. **Review Threshold Values**
   - Verify that config thresholds are actually being used
   - Consider if thresholds are still too restrictive despite being "permissive"
   - Test with even more permissive thresholds to validate strategy logic

### Long-Term Improvements

1. **Graceful Degradation**
   - Strategies should work with partial data when possible
   - Reduce minimum requirements where feasible
   - Add fallback logic for missing data

2. **Better Error Messages**
   - All rejection reasons should be logged with context
   - Include shortfall values (how close markets came to passing)
   - Track "close calls" for threshold tuning

3. **Data Quality Metrics**
   - Track data availability per market
   - Identify markets with sufficient data for each strategy
   - Prioritize data collection for high-value markets

---

## Next Steps

1. ✅ **Completed:** Create diagnostic tools
2. ✅ **Completed:** Enhance strategy logging
3. ⏳ **In Progress:** Run full diagnostics on production data
4. ⏳ **Pending:** Generate individual strategy findings reports
5. ⏳ **Pending:** Apply fixes based on findings
6. ⏳ **Pending:** Validate fixes with test runs

---

## Files Modified

- `scripts/diagnose_agent01_strategies.py` - Created unified diagnostic script
- `scripts/check_agent01_data_requirements.py` - Created data availability checker
- `src/polytrader/signals/polymarket/strategies/value_based_market_selection.py` - Enhanced logging
- `src/polytrader/signals/polymarket/strategies/clear_win_detection.py` - Enhanced logging
- `src/polytrader/signals/polymarket/strategies/momentum_value_strategy.py` - Enhanced logging
- `src/polytrader/signals/polymarket/strategies/mean_reversion_value_strategy.py` - Enhanced logging
- `src/polytrader/signals/polymarket/strategies/time_decay_value_strategy.py` - Enhanced logging

---

## Success Criteria

After fixes are applied:
- ✅ Each strategy generates at least 1 signal when tested with 20 markets
- ✅ Detailed logging shows rejection reasons for non-signal markets
- ✅ Strategies work with available data (graceful degradation)
- ✅ All thresholds use config file (no hardcoded values)
- ✅ Findings reports document all issues and fixes
