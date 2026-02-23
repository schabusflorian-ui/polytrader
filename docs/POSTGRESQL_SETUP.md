# PostgreSQL Setup Guide for Polytrader

This guide covers setting up PostgreSQL for Polytrader with optimizations for high-frequency writes and large-scale usage.

## Quick Start

```bash
# 1. Run the setup script
./scripts/setup_postgresql.sh

# 2. Apply optimized configuration (optional but recommended)
./scripts/apply_postgresql_config.sh

# 3. Verify setup
python scripts/check_postgresql_health.py
```

## Architecture Overview

Polytrader is designed for:
- **High-frequency writes**: 1000s of orderbook snapshots per second
- **Large-scale data**: Millions of rows in time-series tables
- **Real-time queries**: Sub-second response times for trading decisions

### Database Stack

- **PostgreSQL 14+**: Base database
- **TimescaleDB**: Time-series extension (highly recommended)
- **Optimized indexes**: BRIN for time-series, composite for queries
- **Connection pooling**: SQLAlchemy with 20 base + 40 overflow connections

## Installation

### macOS (Homebrew)

```bash
# Install PostgreSQL
brew install postgresql@14
brew services start postgresql@14

# Install TimescaleDB
brew install timescaledb
```

### Linux (Ubuntu/Debian)

```bash
# Install PostgreSQL
sudo apt-get update
sudo apt-get install postgresql-14 postgresql-contrib-14

# Install TimescaleDB
sudo apt-get install timescaledb-2-postgresql-14

# Start PostgreSQL
sudo systemctl start postgresql
sudo systemctl enable postgresql
```

## Setup Script

The `setup_postgresql.sh` script automates:

1. **Database creation**: Creates `polytrader` database
2. **User creation**: Creates `polytrader` user with secure password
3. **TimescaleDB extension**: Installs and enables TimescaleDB
4. **Migrations**: Runs all database migrations in order
5. **Environment file**: Updates `.env` with connection string

### Usage

```bash
# Default setup (uses environment variables or prompts)
./scripts/setup_postgresql.sh

# Custom configuration
DB_NAME=mytrader DB_USER=trader DB_PASSWORD=secret ./scripts/setup_postgresql.sh
```

### Environment Variables

- `DB_NAME`: Database name (default: `polytrader`)
- `DB_USER`: Database user (default: `polytrader`)
- `DB_PASSWORD`: Database password (default: auto-generated)
- `DB_HOST`: Database host (default: `localhost`)
- `DB_PORT`: Database port (default: `5432`)

## Configuration

### Optimized Settings

The `postgresql.conf` file contains production-ready settings:

#### Memory Settings
- `shared_buffers`: 4GB (adjust based on RAM)
- `effective_cache_size`: 12GB (50-75% of RAM)
- `work_mem`: 32MB (per operation)
- `maintenance_work_mem`: 1GB (for VACUUM, CREATE INDEX)

#### Write Performance
- `wal_buffers`: 16MB (WAL buffer size)
- `max_wal_size`: 8GB (auto-checkpoint)
- `checkpoint_timeout`: 15min (checkpoint frequency)
- `commit_delay`: 1000μs (group commits)

#### Autovacuum (Critical for High-Write Tables)
- `autovacuum_max_workers`: 6 (more workers)
- `autovacuum_vacuum_scale_factor`: 0.05 (5% threshold)
- `autovacuum_analyze_scale_factor`: 0.02 (2% threshold)

### Applying Configuration

```bash
# Review the configuration file
cat scripts/postgresql.conf

# Apply settings (creates backup automatically)
./scripts/apply_postgresql_config.sh

# Restart PostgreSQL
# macOS:
brew services restart postgresql@14

# Linux:
sudo systemctl restart postgresql
```

### Configuration Tuning

Adjust settings based on your hardware:

#### For 16GB RAM Server
```conf
shared_buffers = 4GB
effective_cache_size = 12GB
```

#### For 32GB RAM Server
```conf
shared_buffers = 8GB
effective_cache_size = 24GB
```

#### For 64GB RAM Server
```conf
shared_buffers = 16GB
effective_cache_size = 48GB
```

#### For SSD Storage
```conf
random_page_cost = 1.1
effective_io_concurrency = 200
```

## Connection Pooling

Polytrader uses SQLAlchemy connection pooling optimized for high-frequency writes. Pool size and recycle are configurable via environment variables (see `src/polytrader/data/storage/database.py`):

| Env var | Default | Description |
|---------|---------|-------------|
| `DB_SYNC_POOL_SIZE` | 3 | Base sync connections |
| `DB_SYNC_MAX_OVERFLOW` | 2 | Extra sync on demand |
| `DB_ASYNC_POOL_SIZE` | 3 | Base async connections |
| `DB_ASYNC_MAX_OVERFLOW` | 2 | Extra async on demand |
| `DB_POOL_RECYCLE_SECONDS` | 600 | Recycle connections before server idle timeout; reduces "Connection reset by peer" (code default 600; set 300–600 on Railway to stay below proxy/idle timeout) |

**Railway:** Use the **internal** Postgres URL (e.g. from the Railway Postgres plugin: `postgres.railway.internal` or the private URL) for all services in the same project so connections do not go through the public proxy. Set `DB_SYNC_POOL_SIZE` / `DB_ASYNC_POOL_SIZE` and `DB_POOL_RECYCLE_SECONDS` (300–600 recommended; 600 is the code default) so total connections stay under the DB limit; `pool_pre_ping` and `pool_recycle` reduce "Connection reset by peer".

```python
pool_timeout=30       # Wait time for connection
pool_pre_ping=True    # Verify before use
```

### Graceful shutdown (reduces "EOF with open transaction" on deploy)

The API service uses FastAPI lifespan and uvicorn: on SIGTERM (e.g. Railway deployment replacement), uvicorn stops accepting new connections and runs the lifespan shutdown block. Background tasks (correlation monitor, alert delivery, reconciliation) are cancelled with short timeouts (2–5s), so in-flight DB sessions can complete or roll back before the process exits. This reduces connections dropped mid-transaction during deploys. See `src/polytrader/api/main.py` (lifespan shutdown) and `deployment/railway/start-api.sh` (uvicorn as main process).

### Monitoring Connections

```sql
-- Check active connections
SELECT count(*) FROM pg_stat_activity WHERE datname = 'polytrader';

-- Check connection details
SELECT 
    application_name,
    state,
    count(*)
FROM pg_stat_activity
WHERE datname = 'polytrader'
GROUP BY application_name, state;
```

## TimescaleDB

TimescaleDB provides automatic partitioning, compression, and better query performance for time-series data.

### Benefits

1. **Automatic Partitioning**: Tables partitioned by time (daily chunks)
2. **Compression**: 90% size reduction for old data
3. **Continuous Aggregates**: Pre-computed hourly/daily rollups
4. **Better Performance**: 10-100x faster queries on time-series data

### Hypertables

The following tables are converted to hypertables:
- `ohlcv_bars`
- `orderbook_snapshots`
- `trades`
- `signals`

### Compression

Data older than 7 days is automatically compressed:

```sql
-- Check compression stats
SELECT 
    hypertable_name,
    pg_size_pretty(before_compression_total_bytes) AS before,
    pg_size_pretty(after_compression_total_bytes) AS after,
    ROUND(100.0 * (1 - after_compression_total_bytes::numeric / before_compression_total_bytes), 2) AS compression_ratio
FROM timescaledb_information.compressed_hypertable_stats;
```

## Indexes

### BRIN Indexes (Time-Series)

Used for timestamp columns in high-write tables:
- `ohlcv_bars.timestamp`
- `orderbook_snapshots.timestamp`
- `trades.timestamp`
- `signals.timestamp`

**Benefits**: Smaller size, faster writes, ideal for sequential data

### Composite Indexes (Query Optimization)

Common query patterns:
- `(market_id, outcome_id, timestamp DESC)` - Market/outcome queries
- `(market_id, outcome_id, timeframe, timestamp DESC)` - OHLCV queries
- `(status, created_at DESC)` - Order status queries

### Covering Indexes

Include frequently accessed columns to avoid table lookups:
- Orderbook: includes `best_bid_price`, `best_ask_price`, `midpoint`, `spread`
- OHLCV: includes `open`, `high`, `low`, `close`, `volume`

## Monitoring

### Health Check Script

```bash
# Run comprehensive health check
python scripts/check_postgresql_health.py
```

Checks:
- ✓ Connection
- ✓ TimescaleDB installation
- ✓ Required tables
- ✓ Critical indexes
- ✓ Performance metrics
- ✓ Configuration settings

### Key Metrics to Monitor

#### 1. Connection Pool Usage

```sql
SELECT 
    count(*) as total_connections,
    count(*) FILTER (WHERE state = 'active') as active,
    count(*) FILTER (WHERE state = 'idle') as idle
FROM pg_stat_activity
WHERE datname = 'polytrader';
```

#### 2. Table Sizes

```sql
SELECT 
    tablename,
    pg_size_pretty(pg_total_relation_size('public.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size('public.'||tablename) DESC;
```

#### 3. Index Usage

```sql
SELECT 
    schemaname,
    tablename,
    indexname,
    idx_scan,
    idx_tup_read
FROM pg_stat_user_indexes
WHERE schemaname = 'public'
ORDER BY idx_scan DESC;
```

#### 4. Slow Queries

```sql
SELECT 
    query,
    calls,
    total_time,
    mean_time,
    max_time
FROM pg_stat_statements
ORDER BY mean_time DESC
LIMIT 10;
```

#### 5. Autovacuum Activity

```sql
SELECT 
    schemaname,
    tablename,
    last_vacuum,
    last_autovacuum,
    last_analyze,
    last_autoanalyze
FROM pg_stat_user_tables
WHERE schemaname = 'public'
ORDER BY last_autovacuum DESC NULLS LAST;
```

#### 6. Checkpoint Frequency

```sql
SELECT 
    checkpoints_timed,
    checkpoints_req,
    checkpoint_write_time,
    checkpoint_sync_time
FROM pg_stat_bgwriter;
```

## Maintenance

### Regular Maintenance Tasks

#### Daily
- Monitor table sizes
- Check autovacuum activity
- Review slow queries

#### Weekly
- Run `VACUUM ANALYZE` on high-write tables
- Review index usage
- Check compression stats (TimescaleDB)

#### Monthly
- Review and optimize slow queries
- Check for unused indexes
- Review connection pool usage

### Vacuum and Analyze

```sql
-- High-write tables (run daily)
VACUUM ANALYZE orderbook_snapshots;
VACUUM ANALYZE ohlcv_bars;
VACUUM ANALYZE trades;

-- Other tables (run weekly)
VACUUM ANALYZE markets;
VACUUM ANALYZE outcomes;
VACUUM ANALYZE orders;
```

### Reindex (if needed)

If indexes become bloated:

```sql
REINDEX TABLE orderbook_snapshots;
REINDEX TABLE ohlcv_bars;
REINDEX TABLE trades;
```

## Troubleshooting

### Connection Issues

```bash
# Check if PostgreSQL is running
pg_isready -h localhost -p 5432

# Check connection from Python
python -c "from polytrader.data.storage import get_database; get_database()"
```

### Performance Issues

1. **Check connection pool**: Too many connections can cause slowdowns
2. **Review slow queries**: Use `pg_stat_statements`
3. **Check autovacuum**: Ensure it's keeping up with writes
4. **Monitor checkpoint frequency**: Should be every 15 minutes
5. **Review index usage**: Unused indexes slow down writes

### High Write Load

If experiencing write performance issues:

1. **Increase WAL buffers**: `wal_buffers = 32MB`
2. **Adjust checkpoint settings**: Increase `max_wal_size`
3. **Consider async commit**: `synchronous_commit = off` (trade durability for speed)
4. **Increase autovacuum workers**: `autovacuum_max_workers = 8`
5. **Batch writes**: Use `bulk_create` instead of individual inserts

## Production Recommendations

### Hardware

- **CPU**: 4+ cores (8+ recommended)
- **RAM**: 16GB minimum (32GB+ recommended)
- **Storage**: SSD required (NVMe preferred)
- **Network**: Low latency to application servers

### Configuration

- Use dedicated PostgreSQL server (not shared)
- Enable connection pooling (PgBouncer recommended for 100+ connections)
- Set up replication for high availability
- Configure automated backups
- Enable query logging for optimization

### Security

- Use strong passwords
- Restrict network access (firewall rules)
- Use SSL/TLS for connections
- Regular security updates
- Monitor for suspicious activity

## Next Steps

1. Run setup script: `./scripts/setup_postgresql.sh`
2. Apply configuration: `./scripts/apply_postgresql_config.sh`
3. Verify health: `python scripts/check_postgresql_health.py`
4. Run tests: `python scripts/test_production.py`
5. Monitor performance: Use queries in Monitoring section

## Additional Resources

- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [TimescaleDB Documentation](https://docs.timescale.com/)
- [SQLAlchemy Connection Pooling](https://docs.sqlalchemy.org/en/14/core/pooling.html)
- [PostgreSQL Performance Tuning](https://wiki.postgresql.org/wiki/Performance_Optimization)
