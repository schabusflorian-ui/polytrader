# Performance Optimization Plan

**Date**: 2026-01-18  
**System**: Polytrader Trading System  
**Priority**: Medium (Post-Integration Optimization)

---

## Current Performance Baseline

### Known Performance Characteristics:
- **Trading Loop Interval**: ~60 seconds (configurable)
- **Scheduled Tasks**: 12 concurrent tasks
- **Strategy Evaluation**: All registered strategies per market
- **Factor Calculation**: 17+ factors with 60-min cache
- **Database Queries**: 8-10 per market for Phase 2 factors

### Expected After Integration:
- **Strategy Count**: -30-50% (IC filtering removes bad strategies)
- **Signal Quality**: +40% (IC + orderbook validation)
- **Main Loop**: Target < 200ms per iteration

---

## Phase 1: Critical Path Optimization (Week 1)

### 1.1 Strategy Evaluation Profiling ⚡ **PRIORITY 1**

**Problem**: Unknown actual bottleneck - need data first

**Action**:
```python
# Add profiling to TradePlanner._plan_trades_new_framework
import time

def _plan_trades_new_framework(...):
    timings = {}
    
    # Measure market filtering
    t0 = time.time()
    filtered_markets = self.market_filter.filter_markets(...)
    timings['market_filtering'] = time.time() - t0
    
    # Measure strategy selection
    t0 = time.time()
    strategy_selections = self.strategy_selector.select_strategies(...)
    timings['strategy_selection'] = time.time() - t0
    
    # Measure signal generation
    t0 = time.time()
    strategy_results = self.signal_engine.generate_signals_sync(...)
    timings['signal_generation'] = time.time() - t0
    
    # Measure signal aggregation
    t0 = time.time()
    aggregated_signals = self.signal_aggregator.aggregate(...)
    timings['signal_aggregation'] = time.time() - t0
    
    logger.info("trade_planning_timing", **timings, total=sum(timings.values()))
```

**Expected Bottleneck**: Signal generation (300-500ms) or IC calculation (50-100ms)

**File**: `src/polytrader/signals/polymarket/trade_planner.py`

---

### 1.2 IC Calculator Caching 🚀 **HIGH IMPACT**

**Problem**: IC calculation runs on every strategy selection (potentially expensive)

**Current**: No caching
**Target**: Cache IC results for 5 minutes

**Implementation**:
```python
# In ICCalculator class
from functools import lru_cache
from datetime import datetime, timedelta

class ICCalculator:
    def __init__(self, ...):
        self._ic_cache = {}
        self._cache_ttl = timedelta(minutes=5)
    
    def calculate_ic_for_strategy(self, strategy_name: str):
        cache_key = strategy_name
        now = datetime.utcnow()
        
        # Check cache
        if cache_key in self._ic_cache:
            result, cached_time = self._ic_cache[cache_key]
            if now - cached_time < self._cache_ttl:
                return result
        
        # Calculate IC
        result = self._calculate_ic_internal(strategy_name)
        
        # Cache result
        self._ic_cache[cache_key] = (result, now)
        return result
```

**Expected Improvement**: -50ms per strategy selection (assuming 10 strategies)

**File**: `src/polytrader/analytics/ic_calculator.py`

---

### 1.3 Batch Factor Calculation 📊 **HIGH IMPACT**

**Problem**: Factor calculator makes 8-10 DB queries PER MARKET (Phase 2 factors)

**Current**: Sequential per-market calculation
**Target**: Batch calculation for all markets

**Implementation**:
```python
# In FactorCalculator
def calculate_factors_batch(self, markets: list[Market], ...):
    """Calculate factors for multiple markets in batch."""
    
    # Collect all market_ids
    market_ids = [m.id for m in markets]
    
    # Single query for all smart money data
    smart_money_data = self._batch_query_smart_money(market_ids)
    
    # Single query for all whale activity
    whale_data = self._batch_query_whale_activity(market_ids)
    
    # Single query for all market profitability
    profitability_data = self._batch_query_profitability(market_ids)
    
    # Calculate factors per market using pre-fetched data
    results = {}
    for market in markets:
        results[market.id] = self._calculate_from_cached_data(
            market, smart_money_data, whale_data, profitability_data
        )
    
    return results
```

**Expected Improvement**: 8-10 queries → 3-4 queries for ALL markets  
**Reduction**: ~90% DB query count

**File**: `src/polytrader/analytics/factors/factor_calculator.py`

---

## Phase 2: Async Conversion (Week 2)

### 2.1 TradePlanner Async Conversion 🔄 **MEDIUM IMPACT**

**Problem**: `asyncio.to_thread()` wrappers add overhead

**Current**:
```python
# In trading_loop.py
orders = await asyncio.to_thread(
    self.trade_planner.plan_trades,
    account_equity=account_equity,
)
```

**Target**:
```python
# Make TradePlanner.plan_trades async
async def plan_trades(self, ...):
    # Direct async calls, no thread pool
    filtered_markets = await self.market_filter.filter_markets_async(...)
    strategy_selections = await self.strategy_selector.select_strategies_async(...)
    ...
```

**Expected Improvement**: -20-50ms (thread pool overhead)

**Files**:
- `src/polytrader/signals/polymarket/trade_planner.py`
- `src/polytrader/signals/polymarket/market_filter.py`
- `src/polytrader/signals/polymarket/strategy_selector.py`

**Effort**: Medium (requires refactoring multiple classes)

---

### 2.2 Database Connection Pooling 🗄️ **LOW-MEDIUM IMPACT**

**Problem**: Each task creates new DB connections

**Current**: Default SQLAlchemy pool (5 connections)
**Target**: Increase pool size to match concurrent task count

**Implementation**:
```python
# In Database class
engine = create_engine(
    database_url,
    pool_size=20,  # Match scheduled task count
    max_overflow=10,
    pool_pre_ping=True,  # Verify connections
    pool_recycle=3600,  # Recycle after 1 hour
)
```

**Expected Improvement**: -10-20ms (reduced connection wait time)

**File**: `src/polytrader/data/storage/database.py`

---

## Phase 3: Scheduled Task Optimization (Week 3)

### 3.1 Consolidate Overlapping Tasks 📅 **MEDIUM IMPACT**

**Problem**: 12 scheduled tasks with redundant work

**Current Tasks**:
1. `position_price_updates` - Every 30s
2. `order_reconciliation` - Every 60s
3. `equity_refresh` - Every 5min
4. `position_sync` - Every 5min
5. `account_reconciliation` - Daily
6. `drawdown_protection` - Every 30s
7. `market_discovery` - Configurable
8. `signal_generation` - Configurable
9. `resolution_monitoring` - Configurable
10. `health_check` - Configurable
11. `autonomous_system_monitoring` - Continuous (disabled)

**Optimization**:

**Merge Set 1**: Position Management
```python
# NEW: position_valuation_task (Every 2 min)
async def _position_valuation_task(self):
    # Update prices
    updated = await self._update_position_prices()
    
    # Refresh equity if prices changed
    if updated > 0:
        await self._refresh_equity()
```
**Consolidates**: position_price_updates (30s) + equity_refresh (5min)  
**Reduction**: 2 tasks → 1 task

**Merge Set 2**: Reconciliation
```python
# NEW: reconciliation_task (Every 5 min or daily)
async def _reconciliation_task(self, full: bool = False):
    # Order reconciliation (always)
    await self._reconcile_orders()
    
    # Position sync (always)
    await self._sync_positions()
    
    # Account reconciliation (daily only)
    if full:
        await self._reconcile_account()
```
**Consolidates**: order_reconciliation (60s) + position_sync (5min) + account_reconciliation (daily)  
**Reduction**: 3 tasks → 1 task (with flag)

**Remove**: Autonomous System (all features disabled)
**Reduction**: 12 tasks → 8 tasks (-33%)

**Expected Improvement**: -20-30% scheduler overhead, reduced DB connection pressure

**File**: `src/polytrader/orchestration/trading_loop.py`

---

## Phase 4: Advanced Optimizations (Week 4+)

### 4.1 Redis Caching Layer 🔴 **LOW PRIORITY**

**Only implement if**:
- Loop iteration time > 300ms after Phase 1-3
- High DB query load (> 100 QPS)

**Implementation**:
```python
# Replace in-memory factor cache with Redis
from redis import Redis

class FactorService:
    def __init__(self, ...):
        self.redis = Redis(host='localhost', port=6379)
        
    def get_factors_sync(self, market, outcome_id):
        cache_key = f"factors:{market.id}:{outcome_id}"
        
        # Try Redis first
        cached = self.redis.get(cache_key)
        if cached:
            return json.loads(cached)
        
        # Calculate and cache
        factors = self.factor_calculator.calculate_factors(...)
        self.redis.setex(cache_key, 3600, json.dumps(factors))
        return factors
```

**Benefit**: Shared cache across multiple instances (if scaling horizontally)

---

### 4.2 Parallel Strategy Execution 🔀 **LOW PRIORITY**

**Only implement if**: Strategy execution > 200ms after IC filtering

**Implementation**:
```python
# In SignalEngine
async def generate_signals_async(self, markets, strategies, context):
    # Parallel execution with asyncio.gather
    tasks = []
    for strategy in strategies:
        task = asyncio.to_thread(strategy.analyze, market, market_data, context)
        tasks.append(task)
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return [r for r in results if not isinstance(r, Exception)]
```

**Expected Improvement**: -30-50% strategy execution time (if CPU-bound)

---

## Performance Targets

### Critical Metrics:

| Metric | Current (Est.) | Target | Status |
|--------|---------------|---------|--------|
| Main Loop Iteration | 200-500ms | < 200ms | 🎯 |
| Strategy Evaluation | 300-500ms | < 150ms | 🎯 |
| IC Calculation | 50-100ms | < 25ms | ✅ (caching) |
| Factor Calculation | 100-200ms | < 50ms | 🎯 (batching) |
| Signal Aggregation | 10-20ms | < 10ms | ✅ |
| DB Queries/Cycle | 50-100 | < 20 | 🎯 (batching) |
| Scheduled Task Overhead | Unknown | < 50ms | 🎯 (consolidation) |

### Success Criteria:
- ✅ **P50 Latency**: < 200ms per trade planning cycle
- ✅ **P95 Latency**: < 300ms per trade planning cycle
- ✅ **P99 Latency**: < 500ms per trade planning cycle
- ✅ **DB Query Rate**: < 30 queries/second
- ✅ **CPU Usage**: < 30% average
- ✅ **Memory**: < 500MB steady state

---

## Implementation Priority

### DO THIS FIRST (Week 1):
1. ✅ Add profiling to identify actual bottleneck
2. ✅ Implement IC calculator caching (5-minute TTL)
3. ✅ Batch factor calculation queries

**Expected ROI**: 40-60% reduction in loop time

### DO THIS NEXT (Week 2):
4. Database connection pooling (if DB queries are bottleneck)
5. Consolidate scheduled tasks (if scheduler overhead is issue)

**Expected ROI**: Additional 20-30% reduction

### DO LATER (Week 3+):
6. Async conversion (if thread pool is bottleneck)
7. Redis caching (only if scaling horizontally)
8. Parallel strategy execution (only if CPU-bound)

**Expected ROI**: Marginal (10-20%)

---

## Monitoring & Measurement

### Add These Metrics:
```python
# In trade_planner.py
TRADE_PLANNING_DURATION = Histogram(
    'trade_planning_duration_seconds',
    'Time spent in trade planning',
    buckets=[0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
)

STRATEGY_EVALUATION_DURATION = Histogram(
    'strategy_evaluation_duration_seconds',
    'Time spent evaluating strategies',
)

IC_CALCULATION_DURATION = Histogram(
    'ic_calculation_duration_seconds',
    'Time spent calculating IC',
)

FACTOR_CALCULATION_DURATION = Histogram(
    'factor_calculation_duration_seconds',
    'Time spent calculating factors',
)

DB_QUERY_COUNT = Counter(
    'db_query_count_total',
    'Total number of DB queries',
    ['query_type']
)
```

### Dashboard Queries:
```promql
# P95 trade planning latency
histogram_quantile(0.95, trade_planning_duration_seconds_bucket)

# DB query rate
rate(db_query_count_total[1m])

# Strategy evaluation time
avg(strategy_evaluation_duration_seconds)
```

---

## Risk Assessment

### Low Risk Optimizations:
- ✅ IC caching (5-min TTL)
- ✅ Factor batching
- ✅ DB connection pooling
- ✅ Task consolidation

### Medium Risk:
- ⚠️ Async conversion (requires thorough testing)
- ⚠️ Parallel execution (race condition risk)

### High Risk:
- 🔴 Redis caching (adds external dependency)
- 🔴 Major refactoring (breaking changes)

**Recommendation**: Start with low-risk, high-impact optimizations (Phase 1)

---

## Rollback Plan

If optimizations cause issues:

1. **IC Caching Issues**: Reduce TTL from 5min → 1min
2. **Factor Batching Issues**: Revert to per-market calculation
3. **Task Consolidation Issues**: Re-enable individual tasks
4. **Performance Regression**: Feature flag to disable optimization

All optimizations should be feature-flagged:
```python
# In settings
ENABLE_IC_CACHING = True
ENABLE_FACTOR_BATCHING = True
ENABLE_TASK_CONSOLIDATION = False  # Start disabled
```

---

## Conclusion

**Start with Phase 1** (IC caching + factor batching) - these are low-risk, high-impact optimizations that should yield 40-60% performance improvement.

**Measure first, optimize second**. Add profiling to identify the actual bottleneck before implementing Phase 2-4 optimizations.

**Expected Result**: Main loop iteration time reduced from ~400ms → ~150ms, DB queries reduced by 80-90%, better resource utilization.
