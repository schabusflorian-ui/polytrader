# Production Validation Checklist - Trading Loop P0 Fixes

**Deployment**: Commit `129b74e` - Fix P0 blockers preventing trade execution
**Date**: 2026-02-24
**Environment**: Railway Production

---

## Pre-Deployment Checks

### Code Review
- [x] All files compile without syntax errors
- [x] Changes are backward-compatible (no breaking changes)
- [x] Commit includes detailed description and rationale

### Rollback Plan
- **Method**: `git revert 129b74e` if critical issues arise
- **Risk**: Low - all changes are additive properties/implementations
- **Downtime**: None expected

---

## Issue 1: Position.market_value AttributeError (P0 - BLOCKER)

### What Changed
- Added `market_value` property to `Position` model in `src/polytrader/core/models.py`
- Calculates notional value: `abs(quantity) * current_price`

### Validation Steps

#### 1. Check for AttributeError Elimination
**Log Query**: Search for `AttributeError` in trading loop logs
```bash
# Railway CLI
railway logs --filter "AttributeError"
```

**Success Criteria**:
- ✅ Zero instances of `'PositionModel' object has no attribute 'market_value'`
- ✅ No crashes in `IntegratedStrategyEvaluator._estimate_tail_risk_impact()`
- ✅ No crashes in `TailRisk._calculate_portfolio_returns()`

**Timeline**: Within first 10 minutes of deployment

---

#### 2. Verify market_value Calculation
**Log Query**: Look for successful tail risk calculations
```bash
# Should see these events after deployment
railway logs --filter "tail_risk_impact"
railway logs --filter "portfolio_returns_calculated"
```

**Success Criteria**:
- ✅ `tail_risk_impact` events logged with `total_position_value > 0`
- ✅ `portfolio_returns_calculated` events showing weighted returns
- ✅ Position market values are reasonable (e.g., $100-$5000 range per position)

**Timeline**: Within first trading cycle (10 seconds)

---

#### 3. Database Query
**Direct DB check** (if accessible):
```sql
-- Verify positions exist and have current_price
SELECT
    market_id,
    outcome_id,
    quantity,
    outcome_token_quantity,
    entry_price,
    current_price,
    updated_at
FROM positions
WHERE current_price IS NOT NULL
LIMIT 10;
```

**Success Criteria**:
- ✅ Positions have non-null `current_price` values
- ✅ No null pointer errors when accessing `market_value`

**Timeline**: On-demand validation

---

## Issue 2: VolatilityCalculator Database Query (P0 - DATA)

### What Changed
- Implemented `_get_prices_from_database()` in `src/polytrader/risk/polymarket/volatility_calculator.py`
- Queries `ohlcv_bars` table for daily closing prices

### Validation Steps

#### 1. Check for Successful Price Loading
**Log Query**: Search for volatility price load events
```bash
railway logs --filter "volatility_prices_loaded"
```

**Success Criteria**:
- ✅ See `volatility_prices_loaded` events with `price_count > 0`
- ✅ Date range shows reasonable lookback (e.g., "2026-01-25 to 2026-02-24")
- ✅ No `volatility_database_query_not_implemented` warnings

**Expected Log Example**:
```json
{
  "event": "volatility_prices_loaded",
  "market_id": "553828",
  "price_count": 30,
  "lookback_days": 30,
  "date_range": "2026-01-25 08:00:00 to 2026-02-24 08:00:00"
}
```

**Timeline**: Within first volatility calculation (~10-30 seconds)

---

#### 2. Verify Volatility Calculation Uses Real Data
**Log Query**: Check for insufficient data warnings
```bash
railway logs --filter "volatility_insufficient_data"
```

**Success Criteria**:
- ✅ Reduction in `volatility_insufficient_data` warnings (was 100%, expect <20%)
- ✅ Most markets should have 20-30 days of price history
- ✅ Only new/recently-added markets should show insufficient data

**Baseline**: Before fix, ALL markets showed `price_count=0`
**Target**: After fix, >80% of markets should have `price_count >= 20`

**Timeline**: Compare first hour of logs post-deployment

---

#### 3. Verify OHLCV Data Exists in Database
**Database Query**:
```sql
-- Check OHLCV bar availability
SELECT
    market_id,
    COUNT(*) as bar_count,
    MIN(timestamp) as earliest,
    MAX(timestamp) as latest
FROM ohlcv_bars
WHERE timeframe = '1d'
  AND timestamp >= NOW() - INTERVAL '30 days'
GROUP BY market_id
ORDER BY bar_count DESC
LIMIT 20;
```

**Success Criteria**:
- ✅ Top markets have 20-30 daily bars
- ✅ Date range covers last 30 days
- ✅ No gaps in daily data

**Timeline**: On-demand validation

---

#### 4. Verify Kelly Sizing Accuracy Improvement
**Log Query**: Check Kelly fraction calculations
```bash
railway logs --filter "position_size_calculated"
```

**Success Criteria**:
- ✅ Kelly fractions are reasonable (typically 0.01 - 0.15)
- ✅ No extreme values (>0.5) due to zero volatility defaults
- ✅ `final_fraction` shows appropriate risk adjustments

**Expected Behavior**: More conservative position sizing when real volatility > default (0.15)

**Timeline**: First position size calculation

---

## Issue 3: mean_reversion_value_strategy Missing estimated_prob (P1 - CORRECTNESS)

### What Changed
- Added `"estimated_prob": str(reversion_target)` to signal metadata

### Validation Steps

#### 1. Check for Warning Elimination
**Log Query**: Search for confidence fallback warnings
```bash
railway logs --filter "using_confidence_as_probability"
```

**Success Criteria**:
- ✅ Zero instances of `"No estimated_prob in metadata, using confidence"`
- ✅ No warnings from `IntegratedStrategyEvaluator` about missing probability

**Timeline**: Within first signal generation cycle

---

#### 2. Verify estimated_prob in Signal Metadata
**Log Query**: Check signal persistence events
```bash
railway logs --filter "mean_reversion_signal"
```

**Expected Log Example**:
```json
{
  "event": "mean_reversion_signal",
  "market_id": "1345690",
  "outcome_id": "1345690-0",
  "direction": 1,
  "current": 0.27,
  "fair": 0.3165,
  "target": 0.3072,
  "edge": 0.0372,
  "confidence": 0.63
}
```

Then check signal metadata in database:
```sql
SELECT
    market_id,
    outcome_id,
    metadata->>'estimated_prob' as estimated_prob,
    metadata->>'confidence' as confidence,
    metadata->>'reversion_target' as reversion_target
FROM signals
WHERE source = 'mean_reversion_value_strategy'
  AND created_at >= NOW() - INTERVAL '1 hour'
LIMIT 10;
```

**Success Criteria**:
- ✅ `estimated_prob` field exists in metadata
- ✅ Value matches `reversion_target` (e.g., "0.3072")
- ✅ `estimated_prob ≠ confidence` (they should be different values)

**Timeline**: First mean reversion signal generated

---

#### 3. Verify Kelly Sizing Uses Correct Probability
**Log Query**: Check edge estimate calculations
```bash
railway logs --filter "edge_estimate_complete"
```

**Success Criteria**:
- ✅ Edge calculations use `estimated_prob` not `confidence`
- ✅ Kelly fractions are more accurate (lower when reversion_target is close to current price)
- ✅ No extreme position sizes due to incorrect probability

**Timeline**: During position sizing for mean reversion signals

---

## Overall System Health Checks

### 1. Trade Execution Rate
**Metric**: Number of trades executed per day

**Baseline**: 0 trades/day (before fix)
**Target**: ≥1 trade/day (after fix)

**Log Query**:
```bash
railway logs --filter "order_placed"
railway logs --filter "trade_executed"
```

**Success Criteria**:
- ✅ At least 1 order placed within 24 hours
- ✅ Signals are no longer 100% rejected
- ✅ Execution validator passes more signals (spread/price checks still apply)

**Timeline**: 24 hours post-deployment

---

### 2. Signal Generation Latency
**Metric**: Time to generate signals per cycle

**Baseline**: 1,372ms (before fix)
**Target**: 1,000-1,400ms (no regression, Phase 2 will improve)

**Log Query**:
```bash
railway logs --filter "high_latency_detected"
railway logs --filter "signal_generation_sync"
```

**Success Criteria**:
- ✅ No new latency spikes introduced
- ✅ Latency remains in 1-1.5 second range
- ✅ Database query time acceptable (<200ms per volatility calc)

**Timeline**: Every signal generation cycle

---

### 3. Error Rate
**Metric**: Errors and exceptions in trading loop

**Log Query**:
```bash
railway logs --filter "level=error"
railway logs --filter "market_processing_failed"
```

**Success Criteria**:
- ✅ Elimination of `AttributeError` exceptions
- ✅ No new exceptions introduced by changes
- ✅ Reduced error rate in `market_processing_failed` events

**Baseline**: ~100% of signals with positions failed
**Target**: <5% error rate

**Timeline**: Continuous monitoring, first 1 hour critical

---

### 4. Position Risk Metrics
**Metric**: Tail risk and portfolio concentration calculations

**Log Query**:
```bash
railway logs --filter "tail_risk"
railway logs --filter "systemic_risk"
```

**Success Criteria**:
- ✅ `tail_risk_impact` calculations complete without error
- ✅ `concentration_risk` metrics calculated
- ✅ Portfolio-level risk metrics are reasonable

**Timeline**: First position evaluation

---

## Regression Testing

### Scenarios to Test

#### Scenario 1: New Market with No OHLCV Data
**Expected Behavior**:
- Volatility calculator should return empty list from DB
- Fall back to default volatility (0.15)
- Log `volatility_insufficient_data` with `price_count=0`
- No crashes, graceful degradation

**Validation**: Check logs for newly added markets

---

#### Scenario 2: Position with No current_price
**Expected Behavior**:
- `position.market_value` should return `None`
- Tail risk calculation should skip positions with `None` market_value
- No division by zero or null pointer errors

**Validation**: Monitor positions table for None current_price entries

---

#### Scenario 3: Signal Without estimated_prob (from other strategies)
**Expected Behavior**:
- IntegratedStrategyEvaluator falls back to confidence
- Logs warning (expected for non-mean-reversion strategies)
- No crashes, continues processing

**Validation**: Check signals from momentum, volume-based strategies

---

## Monitoring Dashboard Metrics

### Key Metrics to Watch (if available)

1. **Trade Execution Count**
   - Hourly: 0 → 0.04+ trades/hour (1+ per day)

2. **Signal-to-Trade Conversion Rate**
   - Before: 0% (all rejected/crashed)
   - After: 5-15% (realistic given execution filters)

3. **Error Rate**
   - AttributeError: 100% → 0%
   - Overall: 10-15% → <5%

4. **Volatility Data Coverage**
   - Markets with real volatility: 0% → 80%+

5. **Position Sizing Distribution**
   - Should see variety: $100-$5000 range
   - No extreme outliers (>$10k single position)

---

## Success Criteria Summary

### Must-Have (Deployment Blocker if Failed)
- ✅ Zero `AttributeError: 'PositionModel' object has no attribute 'market_value'`
- ✅ At least 50% of volatility calculations use DB data (not default)
- ✅ No new exceptions introduced by changes
- ✅ Trading loop completes cycles without crashes

### Should-Have (Fix in Phase 2 if Not Met)
- ✅ At least 1 trade executed within 24 hours
- ✅ >80% of volatility calculations use DB data
- ✅ Zero `using_confidence_as_probability` warnings for mean reversion
- ✅ Kelly sizing shows improved accuracy (smaller positions for high-vol markets)

### Nice-to-Have (Future Optimization)
- Signal generation latency <500ms (Phase 2 target)
- Trade execution rate >5 trades/day
- Position sizing optimal for portfolio growth

---

## Rollback Triggers

Immediately rollback if any of these occur:

1. **New critical errors**: Any new exception type introduced
2. **Service crash**: Trading loop stops running completely
3. **Database connection issues**: Connection pool exhaustion
4. **Data corruption**: Positions showing incorrect market_value (e.g., negative)
5. **Trade execution failures**: Orders placed but immediately rejected by exchange

**Rollback Command**:
```bash
git revert 129b74e
git push origin main
# Railway auto-deploys
```

---

## Timeline

**T+0 (Deployment)**: Deploy to Railway
**T+10min**: Check for AttributeError elimination
**T+30min**: Verify volatility price loading
**T+1hr**: Confirm signal metadata includes estimated_prob
**T+6hr**: Monitor trade execution attempts
**T+24hr**: Validate ≥1 trade executed
**T+48hr**: Full success criteria review

---

## Contact & Escalation

If validation fails:
1. Check Railway logs for specific error messages
2. Review this checklist for specific validation steps
3. Check database state with provided SQL queries
4. If critical: rollback immediately
5. If non-critical: document issue, proceed with Phase 2 fix

---

## Phase 2 Readiness

After validating Phase 1 success, proceed with Phase 2 (Performance Optimization):
- Batch load context data in signal_engine
- Cache kill switch checks
- Target: 1.4s → 400ms latency reduction

Estimated Phase 2 implementation: 2-3 hours
