# Database Migrations

This directory contains SQL migration scripts for the polytrader database schema.

## Important: Migration Naming Convention

**For new migrations:** Always use the next sequential number (e.g., `041_`, `042_`, etc.).

### Historical Note on File Naming

Some migrations have letter suffixes (e.g., `006b_`, `014b_`, `025c_`) due to migrations being added concurrently during development. These suffixes ensure deterministic ordering when sorted alphabetically:

- `006_add_alerts_table.sql` runs before `006b_add_strategy_tracking.sql`
- `025_add_alternative_data_tables.sql` runs before `025c_add_ic_metrics_table.sql`

**Do NOT rename existing migrations** - this could break databases that have already recorded which migrations have been applied.

### Recommended Future Convention

For new migrations, use timestamp-based names to avoid conflicts:

```
YYYYMMDD_NNN_description.sql
```

Example: `20260202_001_add_new_feature.sql`

## Migration Order

Run migrations in this order:

1. **001_add_polymarket_schema.sql** - Creates core Polymarket tables (markets, outcomes, orderbook_snapshots)
2. **002_extend_existing_tables_for_polymarket.sql** - Extends existing tables with market_id/outcome_id support
3. **003_optimize_for_high_frequency.sql** - **CRITICAL** - Adds indexes and optimizations for high-frequency writes
4. **004_timescaledb_hypertables.sql** - **OPTIONAL** - Converts to TimescaleDB hypertables (recommended for production)
5. **005_add_missing_indexes.sql** - Adds additional performance indexes
6. **006_add_alerts_table.sql** - Adds alerts table for monitoring
7. **007_add_account_table.sql** - Adds account management table
8. **008_add_account_transactions_table.sql** - Adds account transaction history
9. **009_add_intelligence_tables.sql** - Adds intelligence/analytics tables
10. **010_add_missing_indexes.sql** - **CRITICAL** - Adds standalone FK indexes and validation constraints
11. **011_add_strategy_persistence.sql** - Adds strategy persistence tables
12. **012_add_strategy_state.sql** - Adds strategy state management
13. **013_add_alt_data_tables.sql** - Adds alternative data sources tables

## Performance Considerations

### High-Frequency Data Tables

These tables will have millions of rows and high write frequency:

- **orderbook_snapshots** - Orderbook snapshots (potentially 1000s per second per market)
- **ohlcv_bars** - Price bars (1 per timeframe per market/outcome)
- **trades** - Trade executions (100s-1000s per day)

### Optimization Strategy

1. **BRIN Indexes** - Used for timestamp columns in time-series tables
   - Smaller than B-tree indexes
   - Faster writes
   - Ideal for sequential data

2. **Composite Indexes** - Optimize common query patterns
   - `(market_id, outcome_id, timestamp)` - Most common pattern
   - Covering indexes include frequently accessed columns

3. **GIN Indexes** - For JSONB columns (orderbook depth data)

4. **Fillfactor** - Set to 90% for high-write tables
   - Leaves room for HOT (Heap Only Tuple) updates
   - Reduces index bloat

5. **TimescaleDB** - **Highly Recommended**
   - Automatic time-based partitioning
   - Compression (90% size reduction)
   - Continuous aggregates (pre-computed rollups)
   - Better query performance

## TimescaleDB Setup

### Installation

```bash
# Ubuntu/Debian
sudo apt install timescaledb-2-postgresql-14

# macOS (Homebrew)
brew install timescaledb

# Enable extension
psql -d polytrader -c "CREATE EXTENSION IF NOT EXISTS timescaledb;"
```

### Benefits

- **Automatic Partitioning**: Tables partitioned by time (daily chunks)
- **Compression**: Data older than 7 days compressed automatically
- **Continuous Aggregates**: Pre-computed hourly/daily rollups
- **Better Performance**: 10-100x faster queries on time-series data

### Migration 004

Run migration 004 **after** migrations 001-003:

```sql
\i migrations/004_timescaledb_hypertables.sql
```

This will:
- Convert time-series tables to hypertables
- Enable compression for old data
- Create continuous aggregates for common queries

## Index Strategy

### Time-Series Tables (BRIN indexes)

- `orderbook_snapshots.timestamp` - BRIN index
- `ohlcv_bars.timestamp` - BRIN index  
- `trades.timestamp` - BRIN index
- `signals.timestamp` - BRIN index

### Composite Indexes (Common Queries)

- `(market_id, outcome_id, timestamp DESC)` - Get data for market/outcome in time range
- `(market_id, outcome_id, timeframe, timestamp DESC)` - OHLCV queries
- `(status, created_at DESC)` - Get recent orders by status

### Covering Indexes (Include frequently accessed columns)

- Orderbook: includes `best_bid_price`, `best_ask_price`, `midpoint`, `spread`
- OHLCV: includes `open`, `high`, `low`, `close`, `volume`
- Trades: includes `price`, `quantity`, `fee`

## Query Performance Tips

1. **Use time ranges**: Always filter by timestamp when querying time-series data
2. **Use market_id + outcome_id**: Composite indexes require both
3. **Use continuous aggregates**: For hourly/daily rollups, query the materialized views
4. **Limit results**: Use LIMIT for recent data queries
5. **Avoid SELECT ***: Only select needed columns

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
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
```

### Check TimescaleDB Compression

```sql
SELECT 
    hypertable_name,
    pg_size_pretty(before_compression_total_bytes) AS before,
    pg_size_pretty(after_compression_total_bytes) AS after,
    ROUND(100.0 * (1 - after_compression_total_bytes::numeric / before_compression_total_bytes), 2) AS compression_ratio
FROM timescaledb_information.compressed_hypertable_stats;
```

## Maintenance

### Vacuum and Analyze

Run regularly (daily recommended):

```sql
VACUUM ANALYZE orderbook_snapshots;
VACUUM ANALYZE ohlcv_bars;
VACUUM ANALYZE trades;
```

### Reindex (if needed)

If indexes become bloated:

```sql
REINDEX TABLE orderbook_snapshots;
REINDEX TABLE ohlcv_bars;
REINDEX TABLE trades;
```

### Update Statistics

After bulk inserts:

```sql
ANALYZE orderbook_snapshots;
ANALYZE ohlcv_bars;
ANALYZE trades;
```
