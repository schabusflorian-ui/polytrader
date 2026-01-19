# Performance Analysis

This document identifies performance bottlenecks, optimization opportunities, and performance targets.

## Performance Targets

| Metric | Target | Current | Status |
|--------|--------|---------|--------|
| **Signal Generation** | <100ms per market | Unknown | ⚠️ Need measurement |
| **Order Execution** | <500ms end-to-end | Unknown | ⚠️ Need measurement |
| **Database Query** | <10ms (indexed) | Unknown | ⚠️ Need measurement |
| **API Call** | <200ms | Unknown | ⚠️ Need measurement |
| **Data Ingestion** | 1000+ events/sec | Unknown | ⚠️ Need measurement |
| **Backtest Speed** | 1 year/minute | Unknown | ⚠️ Need measurement |

## Identified Bottlenecks

### 1. Database Queries

#### Issue: Potential N+1 Query Problem

**Location**: `repositories.py`, signal generation

**Problem**:
```python
# Potential N+1: Querying markets one by one
for market_id in market_ids:
    market = market_repo.get(market_id)  # Separate query per market
```

**Solution**: Batch queries
```python
# Batch query: Get all markets in one query
markets = market_repo.get_by_ids(market_ids)  # Single query
```

**Impact**: High (reduces database round-trips)

**Status**: ⚠️ Need to audit and fix

---

#### Issue: Missing Indexes

**Location**: Database schema

**Problem**: Some queries may not use indexes

**Solution**: Review query patterns, add missing indexes

**Impact**: High (faster queries)

**Status**: ✅ Most indexes in place (see `migrations/003_optimize_for_high_frequency.sql`)

---

#### Issue: Large Result Sets

**Location**: Market discovery, signal generation

**Problem**: Loading all markets/outcomes into memory

**Solution**: Use pagination, streaming
```python
# Instead of loading all
markets = market_repo.list_all()  # Loads everything

# Use pagination
for page in market_repo.list_paginated(page_size=100):
    process_markets(page)
```

**Impact**: Medium (reduces memory usage)

**Status**: ⚠️ Need to implement

---

### 2. API Calls

#### Issue: Sequential API Calls

**Location**: API clients (Gamma, CLOB)

**Problem**: Making API calls one at a time
```python
# Sequential: Slow
for market_id in market_ids:
    market = gamma_client.get_market(market_id)  # One at a time
```

**Solution**: Parallel API calls with async
```python
# Parallel: Fast
tasks = [gamma_client.get_market(mid) for mid in market_ids]
markets = await asyncio.gather(*tasks)
```

**Impact**: High (faster data fetching)

**Status**: ✅ Already using async in some places, need to expand

---

#### Issue: No Caching

**Location**: API clients

**Problem**: Repeated API calls for same data

**Solution**: Add caching layer
```python
@cache(ttl=60)  # Cache for 60 seconds
def get_market(self, market_id: str) -> dict:
    return self.client.get(f"/markets/{market_id}").json()
```

**Impact**: Medium (reduces API calls)

**Status**: ⚠️ Need to implement

---

#### Issue: No Rate Limiting

**Location**: API clients

**Problem**: May exceed API rate limits

**Solution**: Implement rate limiting
```python
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=10))
def get_markets(self):
    # Rate limiting handled by retry logic
    pass
```

**Impact**: Medium (prevents rate limit errors)

**Status**: ✅ Retry logic in place, need rate limiting

---

### 3. Signal Generation

#### Issue: Sequential Strategy Execution

**Location**: `signal_engine.py`

**Problem**: Running strategies sequentially
```python
# Sequential: Slow
for strategy in strategies:
    result = strategy.analyze(market, data, context)
```

**Solution**: Parallel execution (already implemented)
```python
# Parallel: Fast (already using ThreadPoolExecutor)
tasks = [self._generate_signal_async(market, strategy, context) 
         for strategy in strategies]
results = await asyncio.gather(*tasks)
```

**Impact**: High (faster signal generation)

**Status**: ✅ Already implemented

---

#### Issue: Repeated Data Loading

**Location**: Signal generation

**Problem**: Loading same market data multiple times

**Solution**: Cache market data
```python
# Cache market data
@lru_cache(maxsize=100)
def get_market_data(self, market_id: str) -> MarketData:
    return self._load_market_data(market_id)
```

**Impact**: Medium (reduces database queries)

**Status**: ✅ Already using caching in SignalEngine

---

### 4. Memory Usage

#### Issue: Large In-Memory Data Structures

**Location**: Various components

**Problem**: Loading large datasets into memory

**Solution**: Use generators, streaming
```python
# Instead of loading all
all_markets = market_repo.list_all()  # Loads everything

# Use generator
for market in market_repo.list_all_streaming():
    process(market)
```

**Impact**: Medium (reduces memory usage)

**Status**: ⚠️ Need to implement

---

#### Issue: Connection Pool Exhaustion

**Location**: Database connections

**Problem**: Too many database connections

**Solution**: Connection pooling (already implemented)
```python
# Already using connection pooling
pool_size=20,
max_overflow=40,
```

**Impact**: High (prevents connection errors)

**Status**: ✅ Already implemented

---

## Optimization Opportunities

### 1. Database Optimizations

#### Batch Operations

**Current**: Individual inserts
```python
for market in markets:
    market_repo.create(market)  # One insert per market
```

**Optimized**: Batch inserts
```python
market_repo.bulk_create(markets)  # Single insert for all markets
```

**Impact**: High (faster writes)

**Status**: ⚠️ Need to implement bulk operations

---

#### Query Optimization

**Current**: Multiple queries
```python
market = market_repo.get(market_id)
outcomes = outcome_repo.get_by_market(market_id)
bars = bar_repo.get_recent(market_id, outcome_id)
```

**Optimized**: Single query with joins
```python
# Single query with joins
data = market_repo.get_with_outcomes_and_bars(market_id)
```

**Impact**: Medium (faster queries)

**Status**: ⚠️ Need to implement

---

#### Index Optimization

**Current**: Some indexes in place

**Optimized**: Review and add missing indexes
- Composite indexes for common query patterns
- Covering indexes for frequently accessed columns
- GIN indexes for JSONB columns

**Impact**: High (faster queries)

**Status**: ✅ Most indexes in place (see migrations)

---

### 2. API Optimizations

#### Parallel Requests

**Current**: Sequential API calls

**Optimized**: Parallel async requests
```python
# Parallel requests
tasks = [client.get_market(mid) for mid in market_ids]
markets = await asyncio.gather(*tasks)
```

**Impact**: High (faster data fetching)

**Status**: ✅ Partially implemented, need to expand

---

#### Caching

**Current**: In-memory caching in SignalEngine

**Optimized**: Expand caching, plan Redis migration (see DECISION-004)
```python
# Current: In-memory caching
from cachetools import TTLCache

cache = TTLCache(maxsize=1000, ttl=60)

@cache.memoize()
def get_market(self, market_id: str):
    return self.client.get(f"/markets/{market_id}").json()

# Future: Redis caching (Phase 3)
# Will use cache abstraction layer for shared caching
```

**Impact**: Medium (reduces API calls, improves performance)

**Status**: ✅ In-memory caching in place, Redis planned for Phase 3

---

#### Request Batching

**Current**: Individual requests

**Optimized**: Batch requests (if API supports)
```python
# Batch request (if API supports)
markets = client.get_markets(market_ids)  # Single request for multiple markets
```

**Impact**: Medium (reduces API calls)

**Status**: ⚠️ Depends on API support

---

### 3. Signal Generation Optimizations

#### Parallel Strategy Execution

**Current**: ✅ Already implemented

**Optimized**: Continue using ThreadPoolExecutor

**Impact**: High (faster signal generation)

**Status**: ✅ Already implemented

---

#### Data Caching

**Current**: ✅ Already implemented

**Optimized**: Continue using caching

**Impact**: Medium (reduces database queries)

**Status**: ✅ Already implemented

---

#### Incremental Processing

**Current**: Process all markets every time

**Optimized**: Process only changed markets
```python
# Only process markets that changed
changed_markets = market_repo.get_changed_since(last_check)
for market in changed_markets:
    generate_signals(market)
```

**Impact**: Medium (reduces processing time)

**Status**: ⚠️ Need to implement

---

## Performance Monitoring

### Metrics to Track

1. **Latency Metrics**:
   - Signal generation latency
   - Order execution latency
   - Database query latency
   - API call latency

2. **Throughput Metrics**:
   - Signals per second
   - Orders per second
   - Database writes per second
   - API calls per second

3. **Resource Metrics**:
   - CPU usage
   - Memory usage
   - Database connections
   - Network I/O

4. **Error Metrics**:
   - Error rates
   - Timeout rates
   - Circuit breaker state

### Monitoring Tools

1. **OpenTelemetry**: Distributed tracing
2. **Prometheus**: Metrics collection
3. **Grafana**: Visualization
4. **Application Logs**: Structured logging

---

## Performance Testing

### Load Testing

**Tools**: `pytest`, `locust`, `k6`

**Scenarios**:
1. **High Signal Generation**: 100+ markets, 10+ strategies
2. **High Data Ingestion**: 1000+ events/second
3. **High Order Execution**: 100+ orders/second
4. **Database Load**: 10,000+ queries/second

### Benchmarking

**Tools**: `pytest-benchmark`

**Example**:
```python
def test_signal_generation_performance(benchmark):
    result = benchmark(signal_engine.generate_signals, markets, strategies, context)
    assert len(result) > 0
```

---

## Recommendations

### Immediate Actions (High Priority)

1. **Implement Batch Operations** (Database)
   - Add `bulk_create`, `bulk_update` methods
   - Use for high-frequency writes

2. **Add Caching Layer** (API Clients)
   - Cache frequently accessed data
   - Reduce API calls

3. **Optimize Database Queries** (Repositories)
   - Review query patterns
   - Add missing indexes
   - Use batch queries

### Future Improvements (Medium Priority)

4. **Implement Pagination** (Data Loading)
   - Use pagination for large result sets
   - Reduce memory usage

5. **Add Rate Limiting** (API Clients)
   - Prevent rate limit errors
   - Implement backoff strategies

6. **Performance Monitoring** (Observability)
   - Add latency tracking
   - Monitor resource usage

---

*Last updated: 2025-01-16*
