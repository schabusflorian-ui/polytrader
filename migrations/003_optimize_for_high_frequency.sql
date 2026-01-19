-- Migration: Optimize schema for high-frequency writes and millions of rows
-- Description: Adds partitioning, advanced indexes, and performance optimizations
-- Date: 2024-01-16
-- 
-- Performance optimizations:
-- 1. BRIN indexes for time-series data (better than B-tree for sequential writes)
-- 2. Composite indexes for common query patterns
-- 3. GIN indexes for JSONB columns
-- 4. Covering indexes for frequently accessed columns
-- 5. Partitioning support (manual partitioning, TimescaleDB recommended for auto-partitioning)
-- 6. Fillfactor optimization for high-write tables
-- 7. Indexes on foreign keys for join performance

-- ============================================================================
-- OPTIMIZE ORDERBOOK_SNAPSHOTS (High-frequency writes, millions of rows)
-- ============================================================================

-- Drop existing index and recreate with better strategy
DROP INDEX IF EXISTS idx_orderbook_snapshots_timestamp;
DROP INDEX IF EXISTS idx_orderbook_snapshots_market_outcome;

-- BRIN index for timestamp (better for sequential time-series data, smaller, faster writes)
-- BRIN is ideal when data is inserted in chronological order
CREATE INDEX idx_orderbook_snapshots_timestamp_brin 
    ON orderbook_snapshots USING BRIN (timestamp);

-- Composite index for common query: get orderbook for market/outcome in time range
CREATE INDEX idx_orderbook_snapshots_market_outcome_timestamp 
    ON orderbook_snapshots (market_id, outcome_id, timestamp DESC);

-- Covering index for price queries (includes frequently accessed columns)
CREATE INDEX idx_orderbook_snapshots_price_covering 
    ON orderbook_snapshots (market_id, outcome_id, timestamp DESC)
    INCLUDE (best_bid_price, best_ask_price, midpoint, spread);

-- GIN index for JSONB columns (for querying orderbook depth)
CREATE INDEX idx_orderbook_snapshots_bids_gin 
    ON orderbook_snapshots USING GIN (bids);

CREATE INDEX idx_orderbook_snapshots_asks_gin 
    ON orderbook_snapshots USING GIN (asks);

-- Optimize table for high-frequency writes (reduce fillfactor to leave room for HOT updates)
ALTER TABLE orderbook_snapshots SET (fillfactor = 90);

-- ============================================================================
-- OPTIMIZE OHLCV_BARS (High-frequency writes, millions of rows)
-- ============================================================================

-- BRIN index for timestamp (time-series data)
DROP INDEX IF EXISTS idx_ohlcv_bars_timestamp;
CREATE INDEX idx_ohlcv_bars_timestamp_brin 
    ON ohlcv_bars USING BRIN (timestamp);

-- Composite index for market/outcome + timeframe + timestamp (common query pattern)
CREATE INDEX idx_ohlcv_bars_market_outcome_timeframe_timestamp 
    ON ohlcv_bars (market_id, outcome_id, timeframe, timestamp DESC)
    WHERE market_id IS NOT NULL;

-- Composite index for symbol + timeframe + timestamp (legacy support)
CREATE INDEX idx_ohlcv_bars_symbol_timeframe_timestamp 
    ON ohlcv_bars (symbol, timeframe, timestamp DESC)
    WHERE symbol IS NOT NULL;

-- Covering index for price queries (includes OHLCV data)
CREATE INDEX idx_ohlcv_bars_price_covering 
    ON ohlcv_bars (market_id, outcome_id, timestamp DESC)
    INCLUDE (open, high, low, close, volume)
    WHERE market_id IS NOT NULL;

-- Optimize for high-frequency writes
ALTER TABLE ohlcv_bars SET (fillfactor = 90);

-- ============================================================================
-- OPTIMIZE TRADES (High-frequency writes, millions of rows)
-- ============================================================================

-- BRIN index for timestamp
DROP INDEX IF EXISTS idx_trades_timestamp;
CREATE INDEX idx_trades_timestamp_brin 
    ON trades USING BRIN (timestamp);

-- Composite index for market/outcome + timestamp
CREATE INDEX idx_trades_market_outcome_timestamp 
    ON trades (market_id, outcome_id, timestamp DESC)
    WHERE market_id IS NOT NULL;

-- Composite index for symbol + timestamp (legacy)
CREATE INDEX idx_trades_symbol_timestamp 
    ON trades (symbol, timestamp DESC)
    WHERE symbol IS NOT NULL;

-- Index for order_id lookups (common query: get all trades for an order)
CREATE INDEX idx_trades_order_id 
    ON trades (order_id);

-- Covering index for P&L calculations
CREATE INDEX idx_trades_pnl_covering 
    ON trades (market_id, outcome_id, timestamp DESC)
    INCLUDE (price, quantity, fee)
    WHERE market_id IS NOT NULL;

-- Optimize for high-frequency writes
ALTER TABLE trades SET (fillfactor = 90);

-- ============================================================================
-- OPTIMIZE ORDERS (Moderate frequency, but needs fast status lookups)
-- ============================================================================

-- Composite index for status + created_at (common query: get pending orders)
CREATE INDEX idx_orders_status_created_at 
    ON orders (status, created_at DESC);

-- Composite index for market/outcome + status (common query: get orders for market)
CREATE INDEX idx_orders_market_outcome_status 
    ON orders (market_id, outcome_id, status, created_at DESC)
    WHERE market_id IS NOT NULL;

-- Index for broker_order_id lookups
CREATE INDEX idx_orders_broker_order_id 
    ON orders (broker_order_id)
    WHERE broker_order_id IS NOT NULL;

-- ============================================================================
-- OPTIMIZE POSITIONS (Lower frequency, but needs fast lookups)
-- ============================================================================

-- Composite index for market/outcome (common query: get position for market/outcome)
CREATE INDEX idx_positions_market_outcome_covering 
    ON positions (market_id, outcome_id)
    INCLUDE (quantity, outcome_token_quantity, entry_price, current_price)
    WHERE market_id IS NOT NULL;

-- ============================================================================
-- OPTIMIZE SIGNALS (Moderate frequency)
-- ============================================================================

-- Composite index for market/outcome + timestamp (common query: recent signals)
CREATE INDEX idx_signals_market_outcome_timestamp 
    ON signals (market_id, outcome_id, timestamp DESC)
    WHERE market_id IS NOT NULL;

-- Index for timestamp (for time-range queries)
CREATE INDEX idx_signals_timestamp_brin 
    ON signals USING BRIN (timestamp);

-- ============================================================================
-- OPTIMIZE MARKETS (Lower frequency, but needs fast filtering)
-- ============================================================================

-- Composite index for status + end_date (common query: open markets ending soon)
CREATE INDEX idx_markets_status_end_date 
    ON markets (status, end_date)
    WHERE status = 'open';

-- Composite index for category + status (common query: markets by category)
CREATE INDEX idx_markets_category_status 
    ON markets (category, status)
    WHERE category IS NOT NULL;

-- Index for volume queries (for filtering by liquidity)
CREATE INDEX idx_markets_volume_24h 
    ON markets (volume_24h DESC)
    WHERE status = 'open';

-- ============================================================================
-- OPTIMIZE OUTCOMES (Lower frequency, but needs fast price lookups)
-- ============================================================================

-- Composite index for market_id + price (common query: outcomes sorted by price)
CREATE INDEX idx_outcomes_market_price 
    ON outcomes (market_id, price DESC);

-- Index for is_winning (common query: get winning outcomes)
CREATE INDEX idx_outcomes_is_winning 
    ON outcomes (is_winning)
    WHERE is_winning IS NOT NULL;

-- ============================================================================
-- ADDITIONAL PERFORMANCE OPTIMIZATIONS
-- ============================================================================

-- Analyze tables to update statistics (important for query planner)
ANALYZE orderbook_snapshots;
ANALYZE ohlcv_bars;
ANALYZE trades;
ANALYZE orders;
ANALYZE positions;
ANALYZE signals;
ANALYZE markets;
ANALYZE outcomes;

-- ============================================================================
-- PARTITIONING RECOMMENDATIONS (Manual setup, or use TimescaleDB)
-- ============================================================================

-- For PostgreSQL 11+, you can manually partition time-series tables by month/year
-- Example for orderbook_snapshots (uncomment and customize as needed):
/*
-- Create parent table (already exists, but shown for reference)
-- CREATE TABLE orderbook_snapshots (
--     ... columns ...
-- ) PARTITION BY RANGE (timestamp);

-- Create monthly partitions (example for 2024)
-- CREATE TABLE orderbook_snapshots_2024_01 PARTITION OF orderbook_snapshots
--     FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
-- CREATE TABLE orderbook_snapshots_2024_02 PARTITION OF orderbook_snapshots
--     FOR VALUES FROM ('2024-02-01') TO ('2024-03-01');
-- ... etc
*/

-- ============================================================================
-- TIMESCALEDB RECOMMENDATION
-- ============================================================================

-- If using TimescaleDB, convert time-series tables to hypertables:
/*
-- Convert orderbook_snapshots to hypertable (partitioned by time)
SELECT create_hypertable('orderbook_snapshots', 'timestamp', 
    chunk_time_interval => INTERVAL '1 day');

-- Convert ohlcv_bars to hypertable
SELECT create_hypertable('ohlcv_bars', 'timestamp',
    chunk_time_interval => INTERVAL '1 day');

-- Convert trades to hypertable
SELECT create_hypertable('trades', 'timestamp',
    chunk_time_interval => INTERVAL '1 day');

-- Add compression policy (compress data older than 7 days)
SELECT add_compression_policy('orderbook_snapshots', INTERVAL '7 days');
SELECT add_compression_policy('ohlcv_bars', INTERVAL '7 days');
SELECT add_compression_policy('trades', INTERVAL '7 days');

-- Add retention policy (drop data older than 1 year, optional)
-- SELECT add_retention_policy('orderbook_snapshots', INTERVAL '1 year');
*/

-- ============================================================================
-- COMMENTS FOR DOCUMENTATION
-- ============================================================================

COMMENT ON INDEX idx_orderbook_snapshots_timestamp_brin IS 
    'BRIN index for time-series queries on orderbook snapshots. Optimized for sequential writes.';

COMMENT ON INDEX idx_orderbook_snapshots_market_outcome_timestamp IS 
    'Composite index for querying orderbook by market/outcome in time range. Most common query pattern.';

COMMENT ON INDEX idx_ohlcv_bars_timestamp_brin IS 
    'BRIN index for time-series queries on OHLCV bars. Optimized for sequential writes.';

COMMENT ON INDEX idx_trades_timestamp_brin IS 
    'BRIN index for time-series queries on trades. Optimized for sequential writes.';
