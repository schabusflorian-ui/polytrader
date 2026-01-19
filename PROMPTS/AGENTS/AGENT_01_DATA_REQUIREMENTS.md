# Value Hunter Agent - Data Requirements Analysis

**Agent**: Agent 01 (Value Hunter)  
**Analysis Date**: 2026-01-17  
**Status**: Initial Data Discovery Phase

---

## Executive Summary

**CRITICAL FINDING**: Database is currently empty. No markets, OHLCV data, or historical resolutions exist yet.

**Impact**: Cannot implement or test value-based strategies until data is populated.

**Next Steps**:
1. Populate database with current markets
2. Backfill historical price data
3. Identify resolved markets for probability calibration
4. Re-analyze data availability
5. Design strategies based on available data

---

## Data Requirements for Value-Based Strategies

### 1. Historical Market Resolutions (CRITICAL)

**Purpose**: Calibrate probability estimates using historical outcomes

**Why Critical for Value Strategies**:
- Value strategies require estimating "true probability" vs. market price
- Historical resolutions show which outcomes actually occurred
- Enables calculation of historical win rates by category/market type
- Allows calibration of probability models (Bayesian updating)
- Provides ground truth for strategy validation

**Minimum Requirements**:
- **100+ resolved markets** (bare minimum for any calibration)
- **500+ resolved markets** (ideal for robust calibration)
- Distribution across multiple categories (politics, crypto, sports, etc.)
- Mix of outcome probabilities (not just 90%+ favorites)

**Current Status**: ❌ 0 resolved markets (0% of minimum)

**Action Required**:
```bash
# 1. Discover and ingest current markets
python scripts/discover_and_backfill_current.py --target-markets 200 --test-data

# 2. Check for resolved markets in database
# (Markets with resolved_outcome_id set)

# 3. If insufficient resolved markets, may need to:
#    - Wait for current markets to resolve
#    - Import historical market data if available
#    - Design fallback strategies that don't require resolution data
```

---

### 2. OHLCV Price Data

**Purpose**: Price analysis, trend detection, market efficiency assessment

**Why Needed**:
- Compare current price to estimated true probability
- Analyze price movements and volatility
- Detect mispricing patterns
- Backtest strategy performance

**Minimum Requirements**:
- **90 days of hourly OHLCV data** (minimum for backtesting)
- **180+ days of hourly OHLCV data** (ideal for robust backtesting)
- Coverage for 50+ markets minimum
- Multiple timeframes (1h, 4h, 1d) for multi-timeframe analysis

**Current Status**: ❌ 0 OHLCV bars

**Action Required**:
```bash
# Backfill historical data for discovered markets
python scripts/backfill_historical.py --all --days 180

# Or for specific markets
python scripts/backfill_historical.py --market-id <id> --days 180
```

---

### 3. Market Metadata

**Purpose**: Market filtering, category analysis, quality selection

**Required Fields**:
- `category`: Market category (politics, crypto, sports, etc.)
- `volume_24h`: 24-hour trading volume
- `liquidity`: Current liquidity
- `status`: Market status (open, closed, resolved)
- `question`: Market question (for filtering)
- `end_date`: Market expiration date

**Minimum Requirements**:
- 200+ active markets
- Mix of categories
- Volume/liquidity data for filtering

**Current Status**: ❌ 0 markets in database

**Action Required**: Run discovery script (see above)

---

### 4. Outcome Data

**Purpose**: Multi-outcome analysis, margin calculation, arbitrage detection

**Required Data**:
- All outcomes for each market
- Outcome IDs and CLOB token IDs
- Current prices for each outcome

**Minimum Requirements**:
- Complete outcome data for all markets
- Binary markets: 2 outcomes (Yes/No)
- Multi-outcome markets: All possible outcomes

**Current Status**: ❌ No outcome data

**Action Required**: Discovery script will populate outcome data

---

## Strategy Design Implications

### With Current Data (Empty Database)

**Cannot Implement**:
- ❌ Value-based market selection (no data to compare)
- ❌ Clear win detection (no historical patterns)
- ❌ Value research (no resolution history)
- ❌ Sharp betting (no price data)
- ❌ Backtesting (no historical data)

**Can Implement** (theoretical only):
- ✅ Strategy architecture and interfaces
- ✅ Data loading logic
- ✅ Probability estimation algorithms (untested)
- ✅ Signal generation logic (untested)

---

### With Minimal Data (100 resolved, 90 days OHLCV)

**Can Implement**:
- ✅ Basic value-based market selection
- ✅ Simple probability calibration
- ✅ Basic backtesting (3 months)
- ⚠️  Limited clear win detection (small sample)
- ⚠️  Basic value research (limited history)

**Limitations**:
- Small sample size for calibration
- Limited backtesting period
- May not capture diverse market conditions
- Higher uncertainty in probability estimates

---

### With Ideal Data (500+ resolved, 180+ days OHLCV)

**Can Implement**:
- ✅ Full value-based market selection
- ✅ Robust probability calibration by category
- ✅ Clear win detection with confidence
- ✅ Comprehensive value research
- ✅ Sharp betting with historical validation
- ✅ 6+ month backtesting
- ✅ Multi-market, multi-category strategies

**Advantages**:
- Robust calibration across market types
- Sufficient data for walk-forward validation
- Can identify category-specific patterns
- Lower uncertainty in estimates

---

## Recommended Implementation Approach

### Phase 1: Data Acquisition (CURRENT PHASE)

1. **Discover Markets** ⏳
   ```bash
   python scripts/discover_and_backfill_current.py --target-markets 200 --test-data
   ```

2. **Backfill Historical Data** ⏳
   ```bash
   python scripts/backfill_historical.py --all --days 180
   ```

3. **Verify Data Quality** ⏳
   ```bash
   python scripts/analyze_data_requirements.py
   ```

4. **Assess Resolution Data** ⏳
   - Check how many markets are resolved
   - Analyze resolution distribution by category
   - Determine if sufficient for calibration

---

### Phase 2: Strategy Design

**If Sufficient Data (100+ resolved)**:
- Design full value-based strategies
- Include probability calibration
- Plan for historical backtesting

**If Insufficient Data (<100 resolved)**:
- Design simplified strategies
- Use market-implied probabilities as fallback
- Plan for forward testing only
- Consider simpler strategies first:
  - Trend following (requires only OHLCV)
  - Mean reversion (requires only OHLCV)
  - Volume-based signals (requires only OHLCV)

---

### Phase 3: Strategy Implementation

1. **Implement Data Loading**
   - MarketData construction
   - OHLCV data loading
   - Outcome data loading

2. **Implement Probability Estimation**
   - If resolution data available: Use historical calibration
   - If insufficient: Use market-implied probabilities
   - Add margin of safety calculation

3. **Implement Signal Generation**
   - Value detection logic
   - Confidence calculation
   - Signal filtering

4. **Implement Risk Management**
   - Kelly bet sizing
   - Position limits
   - Risk per trade calculation

---

### Phase 4: Backtesting & Validation

1. **Historical Backtest**
   - Run on available historical data
   - Analyze performance metrics
   - Validate strategy logic

2. **Parameter Optimization**
   - Tune key parameters
   - Optimize for Sharpe ratio
   - Validate out-of-sample

3. **Strategy Refinement**
   - Remove underperforming substrategies
   - Enhance successful approaches
   - Add additional filters

---

## Data Quality Requirements

### Minimum Acceptable Quality

- **Completeness**: No gaps > 24 hours in OHLCV data
- **Accuracy**: Prices match actual market prices
- **Timeliness**: Data up-to-date within 1 hour
- **Coverage**: At least 50 markets with complete data
- **Resolutions**: At least 100 resolved markets for calibration

### Data Quality Checks

```python
# Check OHLCV completeness
def check_data_gaps(market_id: str, timeframe: str) -> list:
    """Check for gaps in OHLCV data."""
    bars = load_ohlcv(market_id, timeframe)
    gaps = []
    for i in range(1, len(bars)):
        time_diff = (bars[i].timestamp - bars[i-1].timestamp).total_seconds() / 3600
        if time_diff > 24:  # More than 24 hours
            gaps.append({
                "start": bars[i-1].timestamp,
                "end": bars[i].timestamp,
                "hours": time_diff
            })
    return gaps

# Check resolution data
def check_resolution_distribution() -> dict:
    """Check distribution of resolved markets."""
    resolved = load_resolved_markets()
    by_category = {}
    for market in resolved:
        cat = market.category
        by_category[cat] = by_category.get(cat, 0) + 1
    return by_category
```

---

## Alternative Data Sources (Future)

If primary data is insufficient, consider:

1. **External Data APIs**
   - News sentiment data
   - Social media sentiment
   - Expert forecasts
   - Fundamental data sources

2. **Market Maker Data**
   - Orderbook depth over time
   - Spread history
   - Liquidity patterns

3. **Cross-Platform Data**
   - Compare prices across platforms
   - Arbitrage opportunities
   - Price discrepancies

**Note**: Focus on available data first before adding external dependencies.

---

## Conclusion

**Current Status**: Database is empty, cannot implement strategies yet.

**Immediate Next Steps**:
1. ✅ Document data requirements (DONE - this document)
2. ⏳ Populate database with markets
3. ⏳ Backfill historical data
4. ⏳ Re-analyze data availability
5. ⏳ Design strategies based on available data

**Timeline Estimate**:
- Data acquisition: 2-4 hours (depends on API rate limits)
- Data analysis: 30 minutes
- Strategy design: 2-4 hours
- Strategy implementation: 4-8 hours
- Backtesting: 1-2 hours

**Blocker**: Must complete data acquisition before proceeding with strategy implementation.

---

## For Other Agents

**Key Learnings**:
1. **Always check data first** - Don't assume data exists
2. **Document data requirements early** - Know what you need before implementing
3. **Design for available data** - Don't design for ideal data that doesn't exist
4. **Have fallback strategies** - Be prepared for insufficient data
5. **Data quality matters** - Check for gaps and inconsistencies

**Shared Resources**:
- `scripts/analyze_data_requirements.py` - Data analysis script (created by Agent 01)
- `scripts/discover_and_backfill_current.py` - Data acquisition script (existing)
- `scripts/backfill_historical.py` - Historical data backfill (existing)
- `VALUE_HUNTER_DATA_ANALYSIS.json` - Analysis results (updated by Agent 01)

**Contact**: If you encounter data issues, check this document first or run the analysis script.

---

**Last Updated**: 2026-01-17 by Agent 01 (Value Hunter)
**Next Update**: After data acquisition is complete
