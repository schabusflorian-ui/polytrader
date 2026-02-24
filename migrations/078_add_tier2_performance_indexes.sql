-- Migration: Add indexes to optimize Tier 2 factor calculation performance
-- Purpose: Reduce Tier 2 runtime from ~46 min to ~30-35 min by eliminating table scans
-- Context: Tier 2 processes ~68k markets with ~24 queries each = 1.6M queries/hour
--
-- These indexes target the most expensive query patterns identified in factor_calculator.py:
-- 1. Trader data queries filtering by market_id + trader_tier
-- 2. Category-based queries for momentum calculations
-- 3. Market metrics lookups by market_id + outcome_id

-- Index 1: Composite index for trader market activity queries
-- Query pattern: WHERE market_id = ? AND trader_tier IN ('whale', 'smart_money', ...)
-- Current: idx_trader_market_market on (market_id) requires post-filter on trader_tier
-- New: Composite index eliminates the filter step
-- NOTE: Using regular CREATE INDEX (not CONCURRENTLY) as migration runner uses transactions
CREATE INDEX IF NOT EXISTS idx_trader_market_activity_market_tier
ON trader_market_activity(market_id, trader_tier);

COMMENT ON INDEX idx_trader_market_activity_market_tier IS
'Composite index for factor calculation trader data queries. Pattern: WHERE market_id = ? AND trader_tier IN (...)';

-- Index 2: Composite index for market category queries
-- Query pattern: WHERE category = ? AND status = 'open'
-- Used in category momentum calculations joining markets with factor_scores
CREATE INDEX IF NOT EXISTS idx_markets_category_status
ON markets(category, status)
WHERE category IS NOT NULL;

COMMENT ON INDEX idx_markets_category_status IS
'Supports category momentum factor calculations. Pattern: WHERE category = ? AND status = open';

-- Index 3: Composite index for market metrics lookups
-- Query pattern: WHERE market_id = ? AND outcome_id = ? ORDER BY timestamp DESC LIMIT 1
-- Used in _batch_load_factor_data for each market
CREATE INDEX IF NOT EXISTS idx_market_metrics_market_outcome_ts
ON market_metrics(market_id, outcome_id, timestamp DESC);

COMMENT ON INDEX idx_market_metrics_market_outcome_ts IS
'Optimizes market metrics lookups in factor calculation. Pattern: WHERE market_id = ? AND outcome_id = ? ORDER BY timestamp DESC LIMIT 1';

-- Index 4: Index for fresh factor scores health check
-- Query pattern: WHERE score_date > NOW() - INTERVAL '2 hours'
-- Used every 15 min by health check to count fresh markets
-- NOTE: Full index (not partial) because PostgreSQL partial index WHERE with NOW()
-- evaluates at index creation time, not query time - would become stale.
CREATE INDEX IF NOT EXISTS idx_factor_scores_fresh
ON market_factor_scores(market_id, score_date DESC);

COMMENT ON INDEX idx_factor_scores_fresh IS
'Index for health check fresh factor coverage queries. Supports ORDER BY score_date DESC LIMIT 1 pattern.';
