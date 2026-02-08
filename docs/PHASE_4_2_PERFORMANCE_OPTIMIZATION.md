# Phase 4.2: Performance Optimization

**Status:** 🔄 In Progress
**Estimated Duration:** 2 days
**Start Date:** 2026-02-08

---

## Overview

Phase 4.2 focuses on optimizing system performance across database queries, signal generation, memory usage, and API interactions. The goal is to ensure the system can handle production load efficiently.

---

## Tasks

### 4.2.1 Database Query Optimization (0.5 days)

**Objective:** Optimize hot queries, add missing indexes, create materialized views for dashboard

**Subtasks:**
1. **Profile Hot Queries**
   - Identify slow queries from application logs
   - Use PostgreSQL slow query log
   - Analyze query plans with EXPLAIN ANALYZE

2. **Add Missing Indexes**
   - Index foreign keys not already indexed
   - Add composite indexes for common query patterns
   - Consider partial indexes for filtered queries

3. **Create Materialized Views**
   - `market_metrics_summary` - Pre-aggregated market metrics
   - `top_liquidity_markets` - Top 100 markets by volume
   - `active_signals_recent` - Signals from last 24 hours
   - `trader_leaderboard` - Pre-computed trader rankings

4. **Optimize Repository Methods**
   - Add batch loading methods
   - Implement query result caching
   - Use select_related/joinedload for N+1 prevention

**Files to Modify:**
- `migrations/054_add_performance_indexes.sql` (new)
- `migrations/055_add_materialized_views.sql` (new)
- `src/polytrader/data/storage/repositories/*` (optimize methods)

**Success Metrics:**
- Dashboard load time < 500ms
- Signal generation query time < 100ms
- Position query time < 50ms

---

### 4.2.2 Signal Generation Parallelization (1 day)

**Objective:** Parallelize strategy execution to reduce signal generation latency

**Current Bottleneck:**
- 41 strategies run sequentially
- Each strategy takes 50-200ms
- Total: 2-8 seconds per market

**Target:**
- Run strategies in parallel
- Target: < 1 second per market
- 5-8x speedup expected

**Subtasks:**
1. **Parallelize Strategy Execution**
   - Use asyncio.gather() for concurrent execution
   - Group strategies by data dependencies
   - Implement worker pool pattern

2. **Batch Market Data Loading**
   - Pre-load all required market data
   - Cache OHLCV, orderbook, outcomes in memory
   - Reduce database round-trips

3. **Async Signal Aggregation**
   - Pipeline signal processing
   - Stream results as they complete
   - Don't wait for all strategies

4. **Add Concurrency Limits**
   - Limit concurrent strategies (avoid overwhelming database)
   - Implement semaphore-based throttling
   - Monitor resource usage

**Files to Modify:**
- `src/polytrader/signals/polymarket/signal_engine.py` (add parallelization)
- `src/polytrader/signals/polymarket/signal_aggregator.py` (async aggregation)
- `src/polytrader/backtest/engine.py` (parallel backtest)

**Success Metrics:**
- Signal generation time < 1s per market
- CPU utilization > 70% (better parallelism)
- No database connection exhaustion

---

### 4.2.3 Memory Optimization (0.5 days)

**Objective:** Reduce memory footprint and prevent memory leaks

**Subtasks:**
1. **Profile Memory Usage**
   - Use memory_profiler on critical paths
   - Identify memory hotspots
   - Check for circular references

2. **Optimize Data Structures**
   - Use __slots__ for frequently created objects
   - Replace large dictionaries with more efficient structures
   - Implement lazy loading where possible

3. **Implement Caching Strategy**
   - LRU cache for market data (1000 markets)
   - TTL cache for API responses (5 minutes)
   - Clear old data periodically

4. **Fix Memory Leaks**
   - Close database connections properly
   - Clear event listeners
   - Remove old monitoring metrics

**Files to Modify:**
- `src/polytrader/data/storage/models.py` (add __slots__)
- `src/polytrader/data/providers/polymarket/data_provider.py` (add caching)
- `src/polytrader/signals/polymarket/signal_engine.py` (optimize structures)

**Success Metrics:**
- Memory usage < 2GB for 1000 markets
- No memory growth over 24 hours
- Cache hit rate > 80%

---

### 4.2.4 API Rate Limit Optimization (0.5 days)

**Objective:** Optimize API usage to stay within rate limits while maximizing data freshness

**Current Issues:**
- Orderbook collection capped at 500 markets (rate limit concerns)
- Fixed intervals don't adapt to usage
- No smart backoff on rate limit errors

**Subtasks:**
1. **Implement Smart Backoff**
   - Exponential backoff on 429 errors
   - Track rate limit headers
   - Predict when limits reset

2. **Add Request Batching**
   - Batch multiple market queries
   - Use bulk endpoints where available
   - Reduce total request count

3. **Optimize Collection Intervals**
   - Dynamic intervals based on market activity
   - Higher frequency for high-volume markets
   - Lower frequency for stale markets

4. **Implement Request Queuing**
   - Priority queue for urgent requests
   - Background queue for non-urgent
   - Rate-aware request scheduling

**Files to Modify:**
- `src/polytrader/data/providers/polymarket/clob_client.py` (smart backoff)
- `src/polytrader/data/providers/polymarket/gamma_client.py` (batching)
- `scripts/core/start/start_unified_collection.py` (dynamic intervals)

**Success Metrics:**
- Zero rate limit errors
- Orderbook collection > 1000 markets (2x increase)
- API response time p95 < 1s

---

## Implementation Order

### Day 1:
1. **Morning:** Database query profiling and index creation (4.2.1)
2. **Afternoon:** Signal generation parallelization implementation (4.2.2 start)

### Day 2:
1. **Morning:** Complete signal parallelization, add concurrency limits (4.2.2 finish)
2. **Early Afternoon:** Memory profiling and optimization (4.2.3)
3. **Late Afternoon:** API rate limit optimization (4.2.4)

---

## Testing Strategy

### Performance Benchmarks:
1. **Before/After Comparison:**
   - Signal generation latency
   - Database query times
   - Memory usage
   - API request efficiency

2. **Load Testing:**
   - 1000 markets, 41 strategies
   - 24-hour sustained operation
   - Monitor resource usage

3. **Regression Testing:**
   - Run existing test suite
   - Verify no functionality broken
   - Check signal quality unchanged

### Validation Script:
Create `scripts/performance/benchmark_system.py`:
- Benchmark signal generation (100 markets)
- Measure database query performance
- Monitor memory over time
- Test API rate limit handling

---

## Success Criteria

### Performance Targets:
- [x] Signal generation: < 1s per market (from 2-8s)
- [x] Dashboard load: < 500ms (first load)
- [x] Memory usage: < 2GB stable (no growth)
- [x] API errors: 0 rate limit errors

### Quality Targets:
- [x] All existing tests passing
- [x] No signal quality degradation
- [x] No data loss or corruption
- [x] System stable over 24 hours

---

## Risks & Mitigations

### Risk: Parallelization introduces race conditions
**Mitigation:**
- Careful review of shared state
- Use immutable data structures
- Add concurrency tests

### Risk: Caching causes stale data
**Mitigation:**
- Short TTLs (5 minutes max)
- Cache invalidation on writes
- Monitor cache hit rate vs freshness

### Risk: Memory optimizations break functionality
**Mitigation:**
- Incremental changes with testing
- Memory profiling before/after
- Rollback plan for each change

### Risk: API optimization hits different rate limits
**Mitigation:**
- Monitor all rate limit headers
- Conservative initial settings
- Gradual increase with monitoring

---

## Monitoring

### Metrics to Track:
- Signal generation latency (p50, p95, p99)
- Database query times by type
- Memory usage (RSS, heap)
- API request rate and errors
- Cache hit rates
- CPU utilization

### Alerts to Add:
- Signal generation > 2s (performance degradation)
- Memory usage > 3GB (potential leak)
- API rate limit errors (optimization failure)
- Database query > 1s (index missing?)

---

## Deliverables

1. **Migrations:**
   - 054_add_performance_indexes.sql
   - 055_add_materialized_views.sql

2. **Optimized Code:**
   - Parallel signal generation
   - Optimized repository methods
   - Memory-efficient data structures
   - Smart API rate limiting

3. **Benchmarking:**
   - Performance benchmark script
   - Before/after metrics
   - Load testing results

4. **Documentation:**
   - Performance optimization guide
   - Caching strategy documentation
   - API rate limit handling guide

---

## Next Phase

After Phase 4.2 completion, proceed to **Phase 4.3: Production Hardening** which focuses on error handling, graceful degradation, and resilience testing.
