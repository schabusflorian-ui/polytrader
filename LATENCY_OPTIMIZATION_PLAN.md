# 🚀 Latency Optimization Plan

**Date**: 2026-01-21  
**Target**: Reduce p95 latency from ~180ms to <100ms (45% improvement)

---

## 🔍 **Bottlenecks Identified**

### 1. **Database Query Pattern** ⚠️ HIGH IMPACT
**Current**: Sequential queries per market
- `get_by_market()` - loads outcomes
- `get_recent()` - loads OHLCV bars  
- `get_recent_snapshot()` - loads orderbook
- **Each market = 3+ database roundtrips**

**Impact**: 30-50ms per market  
**Solution**: Batch loading with single query

### 2. **ThreadPoolExecutor Configuration** ⚠️ MEDIUM IMPACT
**Current**: `max_workers=10` (hardcoded)
**System**: 8 CPU cores available
**Problem**: Not optimally tuned for system

**Impact**: Suboptimal parallelization
**Solution**: Auto-tune to `CPU_COUNT + 2` = 10 workers (already optimal!)

### 3. **Cache TTL Too Short** ⚠️ MEDIUM IMPACT
**Current**: 60 seconds TTL
**Problem**: Market data doesn't change that fast
**Impact**: Cache misses force expensive DB queries

**Solution**: Increase to 300s (5 min) for stable markets

### 4. **Indicator Calculation** ⚠️ LOW IMPACT  
**Current**: All indicators calculated on every load
**Problem**: Many strategies don't use all indicators
**Impact**: 10-20ms wasted computation

**Solution**: Lazy indicator calculation

### 5. **No Query Result Batching** ⚠️ HIGH IMPACT
**Current**: Each strategy result saved individually
**Problem**: N writes for N results
**Impact**: DB connection overhead

**Solution**: Batch insert results

---

## 🎯 **Optimization Strategy**

### Phase 1: Database Query Optimization (60% of gains)
1. **Batch Load Market Data**
   - Load outcomes for ALL markets in one query
   - Load OHLCV for ALL markets in one query  
   - Load orderbooks for ALL markets in one query
   - Reduce 3N queries → 3 queries

2. **Optimize Query Structure**
   - Use JOIN instead of separate queries
   - Add indexes if missing
   - Use LIMIT wisely

### Phase 2: Caching Optimization (20% of gains)
1. **Increase Cache TTL**
   - Change from 60s → 300s (5 min)
   - Add tiered caching (short-term + long-term)

2. **Warm Cache on Startup**
   - Pre-load top 100 markets
   - Reduces cold-start latency

### Phase 3: Computation Optimization (15% of gains)
1. **Lazy Indicator Calculation**
   - Only calculate when accessed
   - Cache calculated indicators

2. **Optimize Pandas Operations**
   - Use numpy where possible
   - Vectorize indicator calculations

### Phase 4: Result Persistence (5% of gains)
1. **Batch Insert Results**
   - Collect results and insert in batches of 100
   - Reduce DB connection overhead

---

## 📊 **Expected Performance Improvements**

| Optimization | Current | After | Improvement |
|-------------|---------|-------|-------------|
| Batch Loading | 50ms | 10ms | **-80%** |
| Cache TTL | 30% miss | 10% miss | **-67%** |
| Lazy Indicators | 15ms | 5ms | **-67%** |
| Batch Insert | 10ms | 2ms | **-80%** |
| **TOTAL p95** | **180ms** | **~85ms** | **-53%** |

---

## ✅ **Implementation Plan**

### Step 1: Batch Data Loading (30 min)
```python
def _batch_load_market_data(markets: List[Market]) -> Dict[str, MarketData]:
    """Load data for multiple markets in one query."""
    market_ids = [m.id for m in markets]
    
    with db.session() as session:
        # Single query for all outcomes
        outcomes = outcome_repo.get_by_markets(market_ids)
        
        # Single query for all OHLCV
        bars = bar_repo.get_recent_batch(market_ids, limit=100)
        
        # Single query for all orderbooks
        orderbooks = orderbook_repo.get_recent_batch(market_ids)
    
    # Build MarketData dict
    return {m.id: build_market_data(m, outcomes, bars, orderbooks) 
            for m in markets}
```

### Step 2: Increase Cache TTL (5 min)
```python
# Change in signal_engine.py
cache_ttl_seconds: int = 300  # Was 60
```

### Step 3: Lazy Indicators (15 min)
```python
class LazyIndicators:
    def __init__(self, ohlcv_data):
        self._ohlcv = ohlcv_data
        self._cache = {}
    
    @property
    def rsi(self):
        if 'rsi' not in self._cache:
            self._cache['rsi'] = calculate_rsi(self._ohlcv)
        return self._cache['rsi']
```

### Step 4: Batch Results (10 min)
```python
async def _batch_persist_results(results: List[StrategyResult]):
    """Persist results in batches."""
    if len(results) >= 100:
        await db.bulk_insert(results)
        results.clear()
```

---

## 📝 **Testing Plan**

1. **Baseline Measurement**
   ```bash
   # Measure current latency
   tail -f logs/trading.log | grep "signal_generation" | head -100
   ```

2. **After Each Optimization**
   - Run same test
   - Compare p50, p95, p99
   - Validate correctness

3. **Load Test**
   - 1000 markets
   - 10 strategies  
   - Measure throughput

---

## 🎲 **Risk Mitigation**

1. **Batch Loading Risk**: Query might be too large
   - **Mitigation**: Limit to 100 markets per batch
   
2. **Cache Staleness**: 5min cache = stale data
   - **Mitigation**: Invalidate cache on orderbook updates
   
3. **Memory Usage**: Batch loading uses more RAM
   - **Mitigation**: Monitor memory, adjust batch size

---

## 🚦 **Ready to Implement?**

**Recommended Order:**
1. ✅ Start with Step 2 (Cache TTL) - **5 minutes, low risk**
2. ✅ Then Step 1 (Batch Loading) - **30 minutes, high impact**
3. ✅ Then Step 3 (Lazy Indicators) - **15 minutes, medium impact**
4. ✅ Finally Step 4 (Batch Results) - **10 minutes, low impact**

**Total Time**: ~60 minutes  
**Expected Improvement**: 45-55% latency reduction
