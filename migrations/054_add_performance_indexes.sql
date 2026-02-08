-- Migration: Add performance optimization indexes
-- Date: 2026-02-08
-- Description: Adds missing indexes identified through query pattern analysis

-- ============================================================================
-- HIGH PRIORITY INDEXES
-- ============================================================================

-- 1. Market list operations (filtering + sorting)
-- Use case: list_open() - filters by status and sorts by volume
-- Expected benefit: Eliminate sort operation, fast filtering
CREATE INDEX IF NOT EXISTS idx_markets_status_volume_24h
ON markets(status, volume_24h DESC NULLS LAST)
WHERE status IS NOT NULL;

COMMENT ON INDEX idx_markets_status_volume_24h IS
'Optimizes market listing filtered by status and sorted by volume (MarketRepository.list_open)';

-- 2. Market category filtering with volume sort
-- Use case: get_all_by_category() - filters by category, sorts by volume
-- Expected benefit: Fast category filtering with pre-sorted results
CREATE INDEX IF NOT EXISTS idx_markets_category_volume_24h
ON markets(category, volume_24h DESC NULLS LAST)
WHERE category IS NOT NULL;

COMMENT ON INDEX idx_markets_category_volume_24h IS
'Optimizes market listing by category sorted by volume (MarketRepository.get_all_by_category)';

-- 3. Position lookups by market + outcome (Polymarket primary key)
-- Use case: get() with market_id and outcome_id - core access pattern
-- Expected benefit: O(log n) lookup instead of sequential scan
CREATE INDEX IF NOT EXISTS idx_positions_market_outcome
ON positions(market_id, outcome_id)
WHERE market_id IS NOT NULL AND outcome_id IS NOT NULL;

COMMENT ON INDEX idx_positions_market_outcome IS
'Optimizes Polymarket position lookups by market/outcome pair (PositionRepository.get)';

-- 4. Order broker reconciliation (webhook updates)
-- Use case: get_by_broker_order_id() - lookup order by broker's ID
-- Expected benefit: Fast lookup for order status updates from broker
CREATE INDEX IF NOT EXISTS idx_orders_broker_order_id
ON orders(broker_order_id)
WHERE broker_order_id IS NOT NULL;

COMMENT ON INDEX idx_orders_broker_order_id IS
'Optimizes order lookups by broker order ID for webhook reconciliation (OrderRepository.get_by_broker_order_id)';

-- ============================================================================
-- MEDIUM PRIORITY INDEXES
-- ============================================================================

-- 5. Order status filtering
-- Use case: get_by_status() - filter orders by status for reconciliation
-- Expected benefit: Avoid full table scan when checking order statuses
CREATE INDEX IF NOT EXISTS idx_orders_status_created
ON orders(status, created_at DESC);

COMMENT ON INDEX idx_orders_status_created IS
'Optimizes order status filtering with recency sort (OrderRepository.get_by_status)';

-- 6. Position lookups by symbol (traditional trading)
-- Use case: get() with symbol - alternative access path
-- Expected benefit: Fast lookup for traditional stock positions
CREATE INDEX IF NOT EXISTS idx_positions_symbol
ON positions(symbol)
WHERE symbol IS NOT NULL;

COMMENT ON INDEX idx_positions_symbol IS
'Optimizes traditional symbol-based position lookups (PositionRepository.get)';

-- 7. Active positions filtering (non-zero quantity)
-- Use case: get_all_active_positions() - find positions with quantity != 0
-- Expected benefit: Skip archived zero-quantity positions (partial index)
CREATE INDEX IF NOT EXISTS idx_positions_active_quantity
ON positions(id, market_id, outcome_id, symbol, quantity)
WHERE quantity != 0;

COMMENT ON INDEX idx_positions_active_quantity IS
'Partial index for active positions with non-zero quantity (PositionRepository.get_all_active_positions)';

-- 8. OHLCV correlation calculations (latency-sensitive)
-- Use case: get_recent_prices_for_markets() - multi-market correlation analysis
-- Expected benefit: Fast multi-market price retrieval for Kelly sizing
CREATE INDEX IF NOT EXISTS idx_ohlcv_bars_market_timeframe_timestamp
ON ohlcv_bars(market_id, timeframe, timestamp DESC)
WHERE market_id IS NOT NULL;

COMMENT ON INDEX idx_ohlcv_bars_market_timeframe_timestamp IS
'Optimizes multi-market price queries for correlation calculations (OHLCVBarRepository.get_recent_prices_for_markets)';

-- ============================================================================
-- LOW-MEDIUM PRIORITY INDEXES
-- ============================================================================

-- 9. OHLCV symbol-based queries (traditional trading)
-- Use case: get_recent() with symbol parameter
-- Expected benefit: Fast OHLCV lookups for traditional symbols
CREATE INDEX IF NOT EXISTS idx_ohlcv_bars_symbol_timeframe_timestamp
ON ohlcv_bars(symbol, timeframe, timestamp DESC)
WHERE symbol IS NOT NULL;

COMMENT ON INDEX idx_ohlcv_bars_symbol_timeframe_timestamp IS
'Optimizes OHLCV queries by symbol for traditional trading (OHLCVBarRepository.get_recent)';

-- ============================================================================
-- INDEX STATISTICS AND ANALYSIS
-- ============================================================================

-- Analyze tables to update statistics after index creation
ANALYZE markets;
ANALYZE orders;
ANALYZE positions;
ANALYZE ohlcv_bars;

-- Query to check index usage (run after deployment to verify)
-- SELECT
--     schemaname,
--     tablename,
--     indexname,
--     idx_scan as index_scans,
--     idx_tup_read as tuples_read,
--     idx_tup_fetch as tuples_fetched
-- FROM pg_stat_user_indexes
-- WHERE indexname LIKE 'idx_%'
-- ORDER BY idx_scan DESC;
