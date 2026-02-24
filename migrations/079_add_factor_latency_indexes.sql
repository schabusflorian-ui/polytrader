-- Migration 079: Add remaining indexes for factor calculation latency optimization
-- Based on: Quantitative Deep Dive Plan (Phase 1, Week 1)
-- Purpose: Optimize factor calculation queries and real-time ingestion hot paths
-- Impact: 2-5x speedup on factor calculations, faster position price updates

-- =========================================================================
-- Priority 1: Factor Calculation Hot Paths
-- =========================================================================

-- Composite index for category aggregation queries (Tier 3)
-- Used in: factor_calculator.py _batch_load_factor_data() Query 4
-- Query pattern: SELECT AVG(momentum_factor) FROM market_factor_scores
--                WHERE category = ? AND score_date > NOW() - INTERVAL '7 days'
CREATE INDEX IF NOT EXISTS idx_market_factor_scores_category_date
    ON market_factor_scores(category, score_date DESC)
    WHERE category IS NOT NULL;

-- =========================================================================
-- Priority 2: Real-time Ingestion Hot Paths
-- =========================================================================

-- Partial index for active positions (real-time price updates)
-- Used in: realtime_ingestion.py _handle_price_update()
-- Query pattern: SELECT * FROM positions WHERE outcome_id = ? AND status = 'open'
-- Benefit: 10-100x smaller index than full table index
CREATE INDEX IF NOT EXISTS idx_positions_outcome_active
    ON positions(outcome_id)
    WHERE status = 'open';

-- Covering index for outcomes (price lookup optimization)
-- Used in: realtime_ingestion.py, arbitrage detection
-- Query pattern: SELECT price FROM outcomes WHERE id = ?
-- Note: INCLUDE clause requires PostgreSQL 11+, skip for SQLite
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = 'outcomes'
    ) THEN
        -- PostgreSQL: use covering index
        CREATE INDEX IF NOT EXISTS idx_outcomes_id_price
            ON outcomes(id) INCLUDE (price);
    END IF;
EXCEPTION
    WHEN others THEN
        -- SQLite or other DB: skip INCLUDE clause (index already exists on id as PK)
        NULL;
END $$;

-- =========================================================================
-- Index Statistics & Documentation
-- =========================================================================

-- Record migration metadata
DO $$
BEGIN
    -- Log migration execution
    RAISE NOTICE 'Migration 079: Factor latency indexes created';
    RAISE NOTICE 'Added composite index on market_factor_scores(category, score_date DESC)';
    RAISE NOTICE 'Added partial index on positions(outcome_id) WHERE status = open';
    RAISE NOTICE 'Added covering index on outcomes(id) INCLUDE (price) [PostgreSQL only]';
EXCEPTION
    WHEN others THEN NULL;
END $$;

-- =========================================================================
-- Verification Queries (for manual testing)
-- =========================================================================

-- Verify indexes were created:
-- SELECT indexname, tablename, indexdef
-- FROM pg_indexes
-- WHERE tablename IN ('market_factor_scores', 'positions', 'outcomes')
-- AND indexname LIKE '%_079%' OR indexname IN (
--     'idx_market_factor_scores_category_date',
--     'idx_positions_outcome_active',
--     'idx_outcomes_id_price'
-- );

-- Test query performance (should use new indexes):
-- EXPLAIN ANALYZE
-- SELECT AVG(momentum_factor)
-- FROM market_factor_scores
-- WHERE category = 'Politics' AND score_date > NOW() - INTERVAL '7 days';

-- EXPLAIN ANALYZE
-- SELECT * FROM positions WHERE outcome_id = 'test' AND status = 'open';
