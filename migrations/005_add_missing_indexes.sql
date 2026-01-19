-- Migration: Add missing indexes for performance
-- Description: Adds indexes for positions by market_id and category queries
-- Date: 2024-01-16

-- Index for positions by market_id (for exposure calculation)
CREATE INDEX IF NOT EXISTS idx_positions_market_id 
    ON positions(market_id)
    WHERE market_id IS NOT NULL;

-- Index for markets by category (for category exposure calculation)
CREATE INDEX IF NOT EXISTS idx_markets_category_not_null 
    ON markets(category)
    WHERE category IS NOT NULL;

-- Composite index for positions by market_id and outcome_id (for position lookups)
CREATE INDEX IF NOT EXISTS idx_positions_market_outcome_covering 
    ON positions(market_id, outcome_id)
    INCLUDE (quantity, outcome_token_quantity, entry_price, current_price)
    WHERE market_id IS NOT NULL AND outcome_id IS NOT NULL;

-- Index for trades by market_id and outcome_id (for P&L calculations)
CREATE INDEX IF NOT EXISTS idx_trades_market_outcome_covering 
    ON trades(market_id, outcome_id, timestamp DESC)
    INCLUDE (price, quantity, fee)
    WHERE market_id IS NOT NULL AND outcome_id IS NOT NULL;

-- Index for orders by market_id and outcome_id (for order lookups)
CREATE INDEX IF NOT EXISTS idx_orders_market_outcome_created 
    ON orders(market_id, outcome_id, created_at DESC)
    WHERE market_id IS NOT NULL AND outcome_id IS NOT NULL;

-- Analyze tables to update statistics
ANALYZE positions;
ANALYZE markets;
ANALYZE trades;
ANALYZE orders;

-- Comments
COMMENT ON INDEX idx_positions_market_id IS 
    'Index for querying positions by market_id (used in exposure calculations)';

COMMENT ON INDEX idx_markets_category_not_null IS 
    'Index for querying markets by category (used in category exposure calculations)';
