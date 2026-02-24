-- Migration: Add indexes to optimize Tier 2 factor calculation performance
-- Purpose: Reduce Tier 2 runtime from ~46 min to ~30-35 min by eliminating table scans
-- Context: Tier 2 processes ~68k markets with ~24 queries each = 1.6M queries/hour
--
-- These indexes target the most expensive query patterns identified in factor_calculator.py:
-- 1. Category-based queries for momentum calculations
-- 2. Market metrics lookups by market_id + outcome_id
-- 3. Fresh factor scores health check
--
-- NOTE: Removed trader_market_activity(market_id, trader_tier) index - trader_tier column
-- doesn't exist in that table. The tier filter happens via JOIN with trader_profiles,
-- which already has idx_trader_profiles_tier.

-- Index 1: Composite index for market category queries
-- Query pattern: WHERE category = ? AND status = 'open'
-- Used in category momentum calculations joining markets with factor_scores
CREATE INDEX IF NOT EXISTS idx_markets_category_status
ON markets(category, status)
WHERE category IS NOT NULL;

COMMENT ON INDEX idx_markets_category_status IS
'Supports category momentum factor calculations. Pattern: WHERE category = ? AND status = open';

-- Index 2: Composite index for market metrics lookups
-- Query pattern: WHERE market_id = ? AND outcome_id = ? ORDER BY timestamp DESC LIMIT 1
-- Used in _batch_load_factor_data for each market
CREATE INDEX IF NOT EXISTS idx_market_metrics_market_outcome_ts
ON market_metrics(market_id, outcome_id, timestamp DESC);

COMMENT ON INDEX idx_market_metrics_market_outcome_ts IS
'Optimizes market metrics lookups in factor calculation. Pattern: WHERE market_id = ? AND outcome_id = ? ORDER BY timestamp DESC LIMIT 1';

-- Index 3: Index for fresh factor scores health check
-- Query pattern: WHERE score_date > NOW() - INTERVAL '2 hours'
-- Used every 15 min by health check to count fresh markets
-- NOTE: Full index (not partial) because PostgreSQL partial index WHERE with NOW()
-- evaluates at index creation time, not query time - would become stale.
CREATE INDEX IF NOT EXISTS idx_factor_scores_fresh
ON market_factor_scores(market_id, score_date DESC);

COMMENT ON INDEX idx_factor_scores_fresh IS
'Index for health check fresh factor coverage queries. Supports ORDER BY score_date DESC LIMIT 1 pattern.';
