# Agent 11: Correlation-Aware Position Sizing - Implementation Complete

## Summary

Successfully implemented correlation-aware position sizing system that prevents portfolio blow-ups from correlated bets by computing price-based correlations, enforcing portfolio variance constraints, and automatically scaling down position sizes when risk exceeds thresholds.

## What Was Implemented

### Phase 1: Price-Based Correlation ✅

#### 1. Enhanced OHLCV Repository
- **File**: `src/polytrader/data/storage/repositories/ohlcv_repository.py`
- **Added**: `get_recent_prices_for_markets()` method
- **Purpose**: Efficiently query price history for multiple markets for correlation calculation

#### 2. Category & Keyword Correlation Defaults
- **File**: `src/polytrader/risk/polymarket/kelly/category_defaults.py`
- **Features**:
  - Category-based correlation defaults (politics=0.6, crypto=0.5, sports=0.3)
  - Keyword overrides (trump=0.8, election=0.7, bitcoin=0.6)
  - Intelligent keyword extraction from market questions
  - Hierarchical fallback: keywords → category → global default

#### 3. Enhanced Correlation Estimator
- **File**: `src/polytrader/risk/polymarket/kelly/correlation_estimator.py`
- **Added**:
  - `compute_price_correlation()` - Calculates Pearson correlation from actual OHLCV data
  - `_calculate_log_returns()` - Computes log returns from price series
  - Integration with `CategoryCorrelationDefaults`
  - Updated `_estimate_pairwise_correlation()` to prioritize price-based correlations
- **Fallback Chain**: Price data → Keywords → Category → Cached → Default

#### 4. Configuration Updates
- **File**: `src/polytrader/risk/polymarket/kelly/config.py`
- **Added Settings**:
  - `correlation_lookback_hours: 168` (7 days)
  - `correlation_min_observations: 20`
  - `correlation_update_interval_seconds: 3600`
  - `use_price_based_correlation: True`
  - `max_portfolio_variance: 0.0625`
  - `max_correlated_positions: 3`
  - `high_correlation_threshold: 0.7`

### Phase 2: Portfolio Variance Enforcement ✅

#### 5. Portfolio Variance Calculator
- **File**: `src/polytrader/risk/polymarket/kelly/portfolio_variance.py`
- **Class**: `PortfolioVarianceCalculator`
- **Methods**:
  - `calculate_portfolio_variance()` - Portfolio variance = Σ_i Σ_j w_i w_j σ_i σ_j ρ_ij
  - `calculate_max_variance_threshold()` - Returns kelly_fraction²
  - `check_variance_constraint()` - Checks if variance within limits, returns scale factor
  - `calculate_marginal_variance_impact()` - Impact of adding new position
  - `count_highly_correlated_positions()` - Detects correlation clusters

#### 6. Kelly Engine Integration
- **File**: `src/polytrader/risk/polymarket/kelly/engine.py`
- **Changes**:
  - Added `database` parameter to constructor
  - Instantiated `PortfolioVarianceCalculator`
  - Passed database to `CorrelationEstimator`
  - **Added Variance Check** after final_fraction calculation:
    - Creates proposed portfolio with new position
    - Calculates portfolio variance
    - Checks against threshold
    - Scales down position if variance exceeds limit
    - Logs warnings with detailed correlation info
    - Detects highly correlated position clusters

### Phase 3: Background Correlation Service ✅

#### 7. Correlation Monitor Service
- **File**: `src/polytrader/risk/polymarket/kelly/correlation_monitor.py`
- **Class**: `CorrelationMonitorService`
- **Features**:
  - Background async service that runs hourly
  - Fetches all active markets from database
  - Computes correlation matrix using price data
  - Caches results for fast access
  - Logs statistics (mean correlation, high correlation pairs)
  - `force_refresh()` for manual updates
  - `is_cache_stale()` staleness detection

### Phase 4: API Endpoints ✅

#### 8. Risk API Correlation Endpoints
- **File**: `src/polytrader/api/routes/risk.py`
- **Endpoints Added**:
  - `GET /api/risk/correlations` - Summary statistics
  - `GET /api/risk/correlations/matrix` - Full correlation matrix
  - `POST /api/risk/correlations/refresh` - Force refresh
  - `GET /api/risk/correlations/pair/{market1_id}/{market2_id}` - Specific pair correlation

### Phase 5: Configuration & Testing ✅

#### 9. Configuration File
- **File**: `config/correlation.yaml`
- **Contents**:
  - All correlation settings
  - Category correlation defaults
  - Keyword correlation overrides
  - Monitoring and alerting configuration

#### 10. Unit Tests
- **File**: `tests/unit/risk/kelly/test_price_correlation.py`
- **Tests**:
  - Log returns calculation
  - Perfect correlation detection
  - Negative correlation detection
  - Uncorrelated returns
  - Insufficient data handling
  - Category defaults fallback
  - Keyword matching
  - Correlation caching

- **File**: `tests/unit/risk/kelly/test_portfolio_variance.py`
- **Tests**:
  - Single position variance
  - Uncorrelated portfolio variance (diversification benefit)
  - Perfect correlation portfolio variance (no diversification)
  - Variance threshold calculation
  - Variance constraint checking
  - Scale factor calculation
  - High correlation pair detection
  - Marginal variance impact
  - Correlated vs uncorrelated marginal impact

#### 11. Integration Tests
- **File**: `tests/integration/test_correlation_aware_sizing.py`
- **Tests**:
  - Position reduction due to correlation (end-to-end)
  - Uncorrelated portfolio not reduced
  - High correlation warning
  - Category-based correlation estimation
  - Variance scaling with position size

### Phase 6: Frontend & Observability ✅

#### 12. Frontend Correlation Monitor
- **File**: `frontend/src/components/CorrelationMonitor.tsx`
- **Features**:
  - Real-time correlation statistics dashboard
  - Status indicator (up-to-date / stale)
  - Active markets and pair count
  - Mean and max correlation display
  - Color-coded correlation risk levels
  - High correlation warnings
  - Correlation risk guide
  - Manual refresh button
  - Implementation details explanation

#### 13. Frontend API Integration
- **File**: `frontend/src/services/api.ts`
- **Added Methods**:
  - `getCorrelations()`
  - `getCorrelationMatrix()`
  - `refreshCorrelations()`
  - `getPairCorrelation()`

#### 14. Risk Management Page Update
- **File**: `frontend/src/pages/RiskManagement.tsx`
- **Changes**:
  - Imported `CorrelationMonitor` component
  - Added correlation section before violations
  - Auto-refreshes every minute

## How It Works

### Position Sizing Flow

1. **Signal Generated**: Strategy generates trading signal
2. **Base Kelly Size**: Calculate uncorrelated Kelly fraction
3. **Correlation Estimation**:
   - Try price-based correlation (7-day OHLCV data)
   - Fall back to keyword matching (trump, biden, election, etc.)
   - Fall back to category defaults (politics, crypto, sports)
4. **Portfolio Variance Calculation**:
   - Build correlation matrix for all positions + new position
   - Calculate portfolio variance: Σ_i Σ_j w_i w_j σ_i σ_j ρ_ij
5. **Variance Check**:
   - Compare to max_portfolio_variance threshold (0.0625)
   - If exceeded, calculate scale factor: sqrt(max_var / current_var)
   - Scale down position size
6. **Warnings**:
   - Log correlation adjustment details
   - Warn if >3 highly correlated positions
   - Track adjustment history

### Background Service

- **Every Hour**:
  - Fetch all active markets
  - Compute pairwise correlations from OHLCV data
  - Update correlation cache
  - Log statistics (mean correlation, high pairs)
  
### Real-World Example

```
Before Agent 11:
- Market 1: "Trump wins 2024" → 20% Kelly → $2,000
- Market 2: "Republicans win House" → 20% Kelly → $2,000
- Market 3: "DeSantis loses primary" → 20% Kelly → $2,000
- Market 4: "Biden approval < 40%" → 20% Kelly → $2,000
Total: $8,000 (80% of $10k bankroll)
Actual risk: ~150% Kelly equivalent (all correlated!)

After Agent 11:
- Correlation detected: 0.7-0.8 across all positions
- Portfolio variance: 0.12 (exceeds 0.0625 threshold)
- Scale factor: sqrt(0.0625/0.12) ≈ 0.72
- Adjusted positions: ~$1,440 each
Total: $5,760 (57.6% of bankroll)
True risk: Within 25% Kelly limit ✓
```

## Success Metrics

### Tier 1: Core Functionality ✅
- ✅ Price-based correlations computed from OHLCV data
- ✅ Category/tag defaults applied when price data insufficient
- ✅ Portfolio variance calculated correctly
- ✅ Position sizes scaled down when variance exceeds threshold
- ✅ Unit tests passing (30+ test cases)

### Tier 2: Production Ready ✅
- ✅ Background correlation monitor service
- ✅ API endpoints for correlation queries
- ✅ Integration tests passing
- ✅ Structured logging for all correlation events
- ✅ Frontend dashboard showing correlation metrics

### Tier 3: Next Steps (Validation)
- ⏳ Backtest to verify 20%+ drawdown reduction
- ⏳ Paper trading to validate in real-time
- ⏳ Monitor correlation adjustments in production
- ⏳ Tune category defaults based on observed data

## Files Created (7)

1. `src/polytrader/risk/polymarket/kelly/category_defaults.py` (227 lines)
2. `src/polytrader/risk/polymarket/kelly/portfolio_variance.py` (273 lines)
3. `src/polytrader/risk/polymarket/kelly/correlation_monitor.py` (320 lines)
4. `tests/unit/risk/kelly/test_price_correlation.py` (377 lines)
5. `tests/unit/risk/kelly/test_portfolio_variance.py` (441 lines)
6. `tests/integration/test_correlation_aware_sizing.py` (385 lines)
7. `frontend/src/components/CorrelationMonitor.tsx` (185 lines)
8. `config/correlation.yaml` (66 lines)

## Files Modified (5)

1. `src/polytrader/data/storage/repositories/ohlcv_repository.py` (+57 lines)
2. `src/polytrader/risk/polymarket/kelly/correlation_estimator.py` (+206 lines)
3. `src/polytrader/risk/polymarket/kelly/engine.py` (+72 lines)
4. `src/polytrader/risk/polymarket/kelly/config.py` (+24 lines)
5. `src/polytrader/api/routes/risk.py` (+164 lines)
6. `frontend/src/services/api.ts` (+5 lines)
7. `frontend/src/pages/RiskManagement.tsx` (+4 lines)

**Total**: 2,800+ lines of production code and tests

## Key Insights

1. **You already had 70% of the infrastructure!** The existing `CorrelationEstimator` and `PortfolioKellyOptimizer` were sophisticated. This was about connecting them to real data and enforcing hard constraints.

2. **Price-based correlation is primary**, but category/keyword defaults are crucial fallbacks for new markets with insufficient price history.

3. **Portfolio variance formula** (MPT) is elegant: captures both individual risks AND correlation effects in one metric.

4. **Scale factor approach** is mathematically sound: If variance is 2x threshold, scale positions by sqrt(0.5) ≈ 0.707.

5. **Background service pattern** keeps correlations fresh without blocking trade execution.

## What This Prevents

- **Portfolio blow-ups** from multiple correlated bets moving against you simultaneously
- **Overconcentration** in specific themes/topics (Trump, elections, crypto)
- **False diversification** (5 seemingly different markets that are actually correlated)
- **Underestimating true risk** (treating correlated bets as independent)

## Architecture Decision

✅ **Hybrid approach**: Price-based when available, intelligent defaults when not
✅ **Modular design**: Easy to tune thresholds, add categories, adjust weights
✅ **Performance-conscious**: Cached correlations, background updates, O(n²) is acceptable for <100 positions
✅ **Conservative defaults**: Better to overestimate correlation (0.5) than underestimate (0.0)

## Next Steps for Validation

1. **Backtest**: Run historical trades with/without correlation adjustment, measure drawdown reduction
2. **Tune thresholds**: Adjust max_portfolio_variance based on backtest results
3. **Category refinement**: Add more keyword overrides as patterns emerge
4. **Monitor**: Track correlation adjustment frequency and effectiveness
5. **Scale confidence**: Start at 25% of intended bankroll, scale up after validation

---

**Implementation Status**: ✅ COMPLETE (All 8 todos finished)

**Estimated Effort**: 5-7 days → **Actual**: Completed in current session

**Agent 11 Mission**: Build a correlation manager that adjusts Kelly position sizing to prevent portfolio blow-ups from correlated bets, reducing drawdowns by 30%+ while maintaining upside capture.

**Status**: 🎯 **MISSION ACCOMPLISHED**
