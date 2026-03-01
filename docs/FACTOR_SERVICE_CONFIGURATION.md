# Factor Calculation Service Configuration Guide

## Overview

The Factor Calculation Service runs intensive database queries to calculate market factors across thousands of markets. Proper database connection pool configuration is critical for optimal performance.

## Performance Requirements

**Target Latency:**
- Tier 1 (100 markets, 15 min): <5 minutes total
- Tier 2 (11,000 markets, 60 min): <30 minutes total
- Per-market calculation: <50ms P95

**Concurrency:**
- Tier 1: `max_concurrent=10` tasks
- Tier 2: `max_concurrent=20-30` tasks (with optimized pool)

## Database Connection Pool Configuration

### Recommended Settings (Railway PostgreSQL)

For the **factor-calculation service** specifically, use increased pool limits:

```bash
# Environment Variables (set in Railway dashboard)
DB_ASYNC_POOL_SIZE=15      # Base connection pool size
DB_ASYNC_MAX_OVERFLOW=10   # Additional burst connections
DB_POOL_TIMEOUT=30         # Seconds to wait for connection before failing
DB_POOL_RECYCLE_SECONDS=600  # Recycle connections every 10 min
```

**Total connections:** 15 (base) + 10 (overflow) = **25 connections max**

### Why These Values?

1. **DB_ASYNC_POOL_SIZE=15**
   - Tier 2 runs 20-30 concurrent tasks
   - Each task needs 1 connection
   - 15 base connections handle steady-state load
   - Prevents connection starvation during Tier 2 runs

2. **DB_ASYNC_MAX_OVERFLOW=10**
   - Burst capacity for peak loads (all tiers running simultaneously)
   - Total 25 connections is ~25% of Railway's 100-connection limit
   - Safe margin for other services

3. **DB_POOL_TIMEOUT=30**
   - Fail fast if no connections available
   - Prevents long hangs (previous default was 300s)
   - Alerts operators to pool exhaustion issues quickly

### Default Values (Other Services)

For most other services (paper-trading, api, data-collection), use defaults:

```bash
DB_ASYNC_POOL_SIZE=3       # Conservative default
DB_ASYNC_MAX_OVERFLOW=2    # 5 total connections per service
```

## Monitoring Connection Pool Health

### Check Current Pool Usage

Add this query to your monitoring dashboard:

```sql
SELECT
    pid,
    usename,
    application_name,
    state,
    wait_event_type,
    wait_event,
    query_start,
    state_change
FROM pg_stat_activity
WHERE application_name = 'polytrader'
ORDER BY query_start DESC;
```

### Connection Pool Metrics

Track these metrics in your logs:

1. **Connection Wait Time**
   - Alert if >5 seconds average
   - Indicates pool exhaustion

2. **Failed Connections**
   - Alert if >1% of requests timeout
   - Increase pool_size or reduce concurrency

3. **Idle Connections**
   - Too many idle = wasted resources
   - Reduce pool_size if consistently high

## Railway-Specific Considerations

### Connection Limits

Railway PostgreSQL Pro has ~50-100 max connections shared across **all services**:

```
Services sharing database:
- paper-trading:      8 connections
- api:                 6 connections
- data-collection:     5 connections
- factor-calculation: 25 connections
- background services: 5 connections each
─────────────────────────────────────
Total:                ~50-60 connections
```

### Startup Jitter

Railway services start simultaneously. Use startup jitter to stagger connections:

```python
# Already implemented in database.py
import random
import time

jitter = random.uniform(0, 10)  # 0-10 seconds
time.sleep(jitter)
```

### Connection Recycling

Railway proxy may close idle connections after 10-20 minutes. Recycle connections proactively:

```bash
DB_POOL_RECYCLE_SECONDS=600  # 10 min (default)
```

## Troubleshooting

### Symptom: Tier 2 Takes >60 Minutes

**Diagnosis:**
```python
# Check factor_calculation_service.py logs
grep "tier2_calculation_completed" logs/*.log
```

Look for:
- `duration_seconds > 3600` (exceeds 60 min)
- `failed_count > 5%` of markets

**Fix:**
1. Verify `DB_ASYNC_POOL_SIZE >= 15`
2. Check Railway connection count (should be <80)
3. Profile slow queries (see next section)

### Symptom: TimeoutError: QueuePool limit exceeded

**Diagnosis:**
```
TimeoutError: QueuePool limit of size 3 overflow 2 reached, connection timed out
```

**Fix:**
Increase pool size for this service:
```bash
DB_ASYNC_POOL_SIZE=15
DB_ASYNC_MAX_OVERFLOW=10
```

### Symptom: Connection Reset by Peer

**Diagnosis:**
```
OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
```

**Fix:**
Reduce `DB_POOL_RECYCLE_SECONDS` to recycle connections more frequently:
```bash
DB_POOL_RECYCLE_SECONDS=300  # 5 min instead of 10 min
```

## Query Profiling

### Enable Slow Query Logging

Add to Railway PostgreSQL config:

```sql
ALTER DATABASE polytrader SET log_min_duration_statement = 100;  -- Log queries >100ms
```

### Identify Slow Queries

```sql
SELECT
    calls,
    mean_exec_time,
    max_exec_time,
    query
FROM pg_stat_statements
WHERE query LIKE '%market_factor_scores%'
OR query LIKE '%trader_market_activity%'
ORDER BY mean_exec_time DESC
LIMIT 10;
```

### EXPLAIN ANALYZE

For slow queries identified above:

```sql
EXPLAIN ANALYZE
SELECT AVG(momentum_factor)
FROM market_factor_scores mfs
JOIN markets m ON mfs.market_id = m.id
WHERE m.category = 'Politics'
AND mfs.score_date > NOW() - INTERVAL '7 days';
```

Look for:
- **Seq Scan** on large tables → add index
- **Nested Loop** with high cost → consider hash join
- **Actual time >> Estimated time** → outdated statistics, run `ANALYZE`

## Performance Optimization Checklist

### Phase 1: Database (Week 1)

- [x] Add missing indexes (migration 079)
- [x] Tune connection pool (15 base + 10 overflow)
- [x] Make pool_timeout configurable
- [ ] Profile factor queries with EXPLAIN ANALYZE
- [ ] Add covering indexes where needed

### Phase 2: Application (Week 2)

- [ ] Deploy latency tracking in factor_calculation_service.py
- [ ] Monitor Tier 1/2 P95 latency
- [ ] Verify API rate limits (Gamma, CLOB, Data)
- [ ] Add exponential backoff for 429 errors

### Phase 3: Optimization (Week 3-4)

- [ ] Merge queries (metrics + price history)
- [ ] Implement incremental updates (skip unchanged markets)
- [ ] Gradual concurrency increase (20 → 25 → 30)
- [ ] Smart tier assignment (add Tier 1.5 and Tier 3)

## Expected Performance Gains

| Optimization | Baseline | Target | Expected Gain |
|--------------|----------|--------|---------------|
| Add indexes | Unknown | <50ms P95 per market | 2-5x speedup |
| Tune pool (15+10) | 45-90 min | <30 min (Tier 2) | 2-3x speedup |
| Merge queries | 4 queries/market | 1-2 queries/market | 40% reduction |
| Incremental updates | 100% recalc | ~30% recalc | 3x speedup |
| Concurrency (30) | max_concurrent=20 | max_concurrent=30 | 1.5x speedup |

**Combined:** ~10-15x improvement in Tier 2 runtime (45-90min → 3-5min)

## References

- [Quantitative Deep Dive Plan](/Users/florianschabus/.claude/plans/robust-yawning-garden.md)
- [Database Configuration](/Users/florianschabus/polytrader/src/polytrader/data/storage/database.py)
- [Factor Calculation Service](/Users/florianschabus/polytrader/src/polytrader/analytics/factors/factor_calculation_service.py)
- [Migration 079](/Users/florianschabus/polytrader/migrations/079_add_factor_latency_indexes.sql)
