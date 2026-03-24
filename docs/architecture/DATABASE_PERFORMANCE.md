# Database Performance Guide

## Overview

The polytrader database is optimized for high-frequency writes and millions of rows. This document explains the optimization strategy and best practices.

## Architecture

### Database Choice

- **Base**: PostgreSQL 14+
- **Extension**: TimescaleDB (optional but recommended)
- **Optimization**: BRIN indexes, composite indexes, covering indexes, compression

## High-Frequency Tables

### 1. orderbook_snapshots

**Expected Volume**: 1000s per second per active market
**Optimizations**:
- BRIN index on `timestamp` (sequential writes)
- Composite index: `(market_id, outcome_id, timestamp DESC)`
- Covering index includes price columns
- GIN indexes on JSONB columns (bids/asks)
- Fillfactor 90% (room for HOT updates)
- TimescaleDB hypertable with daily chunks
- Compression for data older than 7 days

**Query Pattern**:
```sql
-- Get recent orderbook for market/outcome
SELECT * FROM orderbook_snapshots
WHERE market_id = '...' AND outcome_id = '...'
  AND timestamp >= NOW() - INTERVAL '1 hour'
ORDER BY timestamp DESC
LIMIT 100;
```

### 2. ohlcv_bars

**Expected Volume**: 1 per timeframe per market/outcome
**Optimizations**:
- BRIN index on `timestamp`
- Composite index: `(market_id, outcome_id, timeframe, timestamp DESC)`
- Covering index includes OHLCV columns
- Fillfactor 90%
- TimescaleDB hypertable
- Continuous aggregates for hourly/daily rollups

**Query Pattern**:
```sql
-- Get OHLCV bars for market/outcome
SELECT * FROM ohlcv_bars
WHERE market_id = '...' AND outcome_id = '...'
  AND timeframe = '1m'
  AND timestamp >= NOW() - INTERVAL '1 day'
ORDER BY timestamp;
```

### 3. trades

**Expected Volume**: 100s-1000s per day
**Optimizations**:
- BRIN index on `timestamp`
- Composite index: `(market_id, outcome_id, timestamp DESC)`
- Index on `order_id` for order lookups
- Covering index for P&L calculations
- Fillfactor 90%
- TimescaleDB hypertable

## Index Strategy

### BRIN Indexes (Block Range Indexes)

Used for timestamp columns in time-series tables.

**Advantages**:
- Much smaller than B-tree indexes (10-100x)
- Faster writes (no index maintenance overhead)
- Ideal for sequential data (time-series)

**When to Use**:
- Time-series data inserted in chronological order
- Queries filter by time ranges
- High write frequency

**Example**:
```sql
CREATE INDEX idx_orderbook_snapshots_timestamp_brin 
    ON orderbook_snapshots USING BRIN (timestamp);
```

### Composite Indexes

Optimize common query patterns.

**Pattern**: `(market_id, outcome_id, timestamp DESC)`

**Why**:
- Most queries filter by market + outcome + time range
- Index supports all three conditions
- DESC for timestamp (most recent first)

**Example**:
```sql
CREATE INDEX idx_orderbook_snapshots_market_outcome_timestamp 
    ON orderbook_snapshots (market_id, outcome_id, timestamp DESC);
```

### Covering Indexes

Include frequently accessed columns to avoid table lookups.

**Pattern**: Index includes columns used in SELECT

**Example**:
```sql
CREATE INDEX idx_orderbook_snapshots_price_covering 
    ON orderbook_snapshots (market_id, outcome_id, timestamp DESC)
    INCLUDE (best_bid_price, best_ask_price, midpoint, spread);
```

### GIN Indexes

For JSONB columns (orderbook depth data).

**Example**:
```sql
CREATE INDEX idx_orderbook_snapshots_bids_gin 
    ON orderbook_snapshots USING GIN (bids);
```

## TimescaleDB Benefits

### Automatic Partitioning

Tables partitioned by time (daily chunks by default).

**Benefits**:
- Faster queries (only scan relevant chunks)
- Easier maintenance (drop old chunks)
- Parallel query execution

### Compression

Data older than 7 days automatically compressed.

**Benefits**:
- 90% size reduction
- Faster queries on compressed data
- Lower storage costs

### Continuous Aggregates

Pre-computed materialized views (hourly/daily rollups).

**Benefits**:
- Instant queries on aggregated data
- Automatically maintained
- No need to compute on-the-fly

**Example**:
```sql
-- Query hourly aggregate instead of raw minute bars
SELECT * FROM ohlcv_bars_hourly
WHERE market_id = '...' AND outcome_id = '...'
  AND bucket >= NOW() - INTERVAL '7 days';
```

## Query Performance Tips

### 1. Always Filter by Time Range

```sql
-- GOOD: Uses BRIN index
WHERE timestamp >= NOW() - INTERVAL '1 hour'

-- BAD: Full table scan
WHERE timestamp > '2024-01-01'
```

### 2. Use Composite Indexes Correctly

```sql
-- GOOD: Uses composite index
WHERE market_id = '...' AND outcome_id = '...' AND timestamp >= ...

-- BAD: Can't use composite index efficiently
WHERE timestamp >= ... AND market_id = '...'
```

### 3. Use Continuous Aggregates for Rollups

```sql
-- GOOD: Query pre-computed aggregate
SELECT * FROM ohlcv_bars_hourly WHERE ...

-- BAD: Aggregate on-the-fly
SELECT time_bucket('1 hour', timestamp), ... FROM ohlcv_bars GROUP BY ...
```

### 4. Limit Results

```sql
-- GOOD: Limit results
SELECT * FROM ... ORDER BY timestamp DESC LIMIT 100;

-- BAD: Fetch all rows
SELECT * FROM ... ORDER BY timestamp DESC;
```

### 5. Select Only Needed Columns

```sql
-- GOOD: Only select needed columns
SELECT timestamp, best_bid_price, best_ask_price FROM ...

-- BAD: Select all columns
SELECT * FROM ...
```

## Bulk Insert Optimization

### Use COPY for Bulk Inserts

```python
# Fast bulk insert
with connection.cursor() as cur:
    cur.copy_expert(
        "COPY orderbook_snapshots (market_id, outcome_id, timestamp, ...) FROM STDIN",
        data_stream
    )
```

### Batch Inserts

```python
# Batch inserts (1000 rows at a time)
values = [(...), (...), ...]
cursor.executemany("INSERT INTO ... VALUES (...)", values)
```

### Disable Indexes During Bulk Load

```sql
-- Temporarily disable indexes
ALTER TABLE orderbook_snapshots SET (fillfactor = 100);
-- ... bulk insert ...
ALTER TABLE orderbook_snapshots SET (fillfactor = 90);
REINDEX TABLE orderbook_snapshots;
```

## Monitoring

### Check Index Usage

```sql
SELECT 
    schemaname,
    tablename,
    indexname,
    idx_scan,
    idx_tup_read,
    idx_tup_fetch
FROM pg_stat_user_indexes
WHERE schemaname = 'public'
ORDER BY idx_scan DESC;
```

### Check Table Sizes

```sql
SELECT 
    tablename,
    pg_size_pretty(pg_total_relation_size('public.' || tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size('public.' || tablename) DESC;
```

### Check Compression Ratio

```sql
SELECT 
    hypertable_name,
    pg_size_pretty(before_compression_total_bytes) AS before,
    pg_size_pretty(after_compression_total_bytes) AS after,
    ROUND(100.0 * (1 - after_compression_total_bytes::numeric / before_compression_total_bytes), 2) AS compression_ratio
FROM timescaledb_information.compressed_hypertable_stats;
```

## Maintenance

### Regular Vacuum

```sql
VACUUM ANALYZE orderbook_snapshots;
VACUUM ANALYZE ohlcv_bars;
VACUUM ANALYZE trades;
```

### Update Statistics

```sql
ANALYZE orderbook_snapshots;
ANALYZE ohlcv_bars;
ANALYZE trades;
```

### Reindex if Needed

```sql
REINDEX TABLE orderbook_snapshots;
REINDEX TABLE ohlcv_bars;
REINDEX TABLE trades;
```

## Expected Performance

### Write Performance

- **Orderbook snapshots**: 10,000+ inserts/second (with proper batching)
- **OHLCV bars**: 1,000+ inserts/second
- **Trades**: 100+ inserts/second

### Query Performance

- **Recent data (last hour)**: < 10ms
- **Time range queries (1 day)**: < 100ms
- **Time range queries (1 month)**: < 1s
- **Continuous aggregates**: < 50ms

### Storage

- **Uncompressed**: ~1GB per million orderbook snapshots
- **Compressed (TimescaleDB)**: ~100MB per million snapshots (90% reduction)
