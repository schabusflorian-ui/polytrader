-- Migration: Convert time-series tables to TimescaleDB hypertables
-- Description: Optimizes time-series tables using TimescaleDB partitioning and compression
-- Date: 2024-01-16
-- 
-- Prerequisites: TimescaleDB extension must be installed
-- Run: CREATE EXTENSION IF NOT EXISTS timescaledb;
--
-- This migration is OPTIONAL but HIGHLY RECOMMENDED for high-frequency data
-- TimescaleDB provides:
-- - Automatic time-based partitioning
-- - Compression (up to 90% size reduction)
-- - Continuous aggregates (materialized views)
-- - Better query performance for time-series data

-- Check if TimescaleDB is available
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        RAISE NOTICE 'TimescaleDB extension not found. Install with: CREATE EXTENSION timescaledb;';
        RAISE NOTICE 'Skipping hypertable creation. Tables will work with standard PostgreSQL.';
        RETURN;
    END IF;
END $$;

-- ============================================================================
-- CONVERT ORDERBOOK_SNAPSHOTS TO HYPERTABLE
-- ============================================================================

-- Convert orderbook_snapshots to hypertable (partitioned by timestamp)
-- Chunk interval: 1 day (adjust based on data volume)
-- Smaller chunks = faster queries on recent data, more chunks to manage
-- Larger chunks = fewer chunks, but slower queries
SELECT create_hypertable(
    'orderbook_snapshots',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

-- Add compression policy (compress data older than 7 days)
-- Compressed data uses ~10% of original size
SELECT add_compression_policy(
    'orderbook_snapshots',
    INTERVAL '7 days',
    if_not_exists => TRUE
);

-- Optional: Add retention policy (automatically drop data older than 1 year)
-- Uncomment if you want automatic data cleanup
-- SELECT add_retention_policy('orderbook_snapshots', INTERVAL '1 year', if_not_exists => TRUE);

-- ============================================================================
-- CONVERT OHLCV_BARS TO HYPERTABLE
-- ============================================================================

SELECT create_hypertable(
    'ohlcv_bars',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

SELECT add_compression_policy(
    'ohlcv_bars',
    INTERVAL '7 days',
    if_not_exists => TRUE
);

-- ============================================================================
-- CONVERT TRADES TO HYPERTABLE
-- ============================================================================

SELECT create_hypertable(
    'trades',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

SELECT add_compression_policy(
    'trades',
    INTERVAL '7 days',
    if_not_exists => TRUE
);

-- ============================================================================
-- CREATE CONTINUOUS AGGREGATES (Materialized Views)
-- ============================================================================

-- Continuous aggregate for hourly OHLCV bars (rollup from minute bars)
-- Automatically maintained by TimescaleDB
CREATE MATERIALIZED VIEW IF NOT EXISTS ohlcv_bars_hourly
WITH (timescaledb.continuous) AS
SELECT 
    market_id,
    outcome_id,
    timeframe,
    time_bucket('1 hour', timestamp) AS bucket,
    FIRST(open, timestamp) AS open,
    MAX(high) AS high,
    MIN(low) AS low,
    LAST(close, timestamp) AS close,
    SUM(volume) AS volume
FROM ohlcv_bars
WHERE market_id IS NOT NULL
GROUP BY market_id, outcome_id, timeframe, bucket;

-- Add refresh policy (refresh every hour)
SELECT add_continuous_aggregate_policy(
    'ohlcv_bars_hourly',
    start_offset => INTERVAL '3 hours',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

-- Continuous aggregate for daily OHLCV bars
CREATE MATERIALIZED VIEW IF NOT EXISTS ohlcv_bars_daily
WITH (timescaledb.continuous) AS
SELECT 
    market_id,
    outcome_id,
    timeframe,
    time_bucket('1 day', timestamp) AS bucket,
    FIRST(open, timestamp) AS open,
    MAX(high) AS high,
    MIN(low) AS low,
    LAST(close, timestamp) AS close,
    SUM(volume) AS volume
FROM ohlcv_bars
WHERE market_id IS NOT NULL
GROUP BY market_id, outcome_id, timeframe, bucket;

SELECT add_continuous_aggregate_policy(
    'ohlcv_bars_daily',
    start_offset => INTERVAL '3 days',
    end_offset => INTERVAL '1 day',
    schedule_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

-- Continuous aggregate for orderbook statistics (hourly)
CREATE MATERIALIZED VIEW IF NOT EXISTS orderbook_stats_hourly
WITH (timescaledb.continuous) AS
SELECT 
    market_id,
    outcome_id,
    time_bucket('1 hour', timestamp) AS bucket,
    AVG(midpoint) AS avg_midpoint,
    AVG(spread) AS avg_spread,
    MIN(best_bid_price) AS min_bid,
    MAX(best_ask_price) AS max_ask,
    COUNT(*) AS snapshot_count
FROM orderbook_snapshots
WHERE market_id IS NOT NULL
GROUP BY market_id, outcome_id, bucket;

SELECT add_continuous_aggregate_policy(
    'orderbook_stats_hourly',
    start_offset => INTERVAL '3 hours',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

-- ============================================================================
-- CREATE INDEXES ON CONTINUOUS AGGREGATES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_ohlcv_bars_hourly_market_outcome_bucket 
    ON ohlcv_bars_hourly (market_id, outcome_id, bucket DESC);

CREATE INDEX IF NOT EXISTS idx_ohlcv_bars_daily_market_outcome_bucket 
    ON ohlcv_bars_daily (market_id, outcome_id, bucket DESC);

CREATE INDEX IF NOT EXISTS idx_orderbook_stats_hourly_market_outcome_bucket 
    ON orderbook_stats_hourly (market_id, outcome_id, bucket DESC);

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON MATERIALIZED VIEW ohlcv_bars_hourly IS 
    'Hourly OHLCV bars aggregated from minute bars. Automatically maintained by TimescaleDB.';

COMMENT ON MATERIALIZED VIEW ohlcv_bars_daily IS 
    'Daily OHLCV bars aggregated from minute bars. Automatically maintained by TimescaleDB.';

COMMENT ON MATERIALIZED VIEW orderbook_stats_hourly IS 
    'Hourly orderbook statistics. Automatically maintained by TimescaleDB.';
