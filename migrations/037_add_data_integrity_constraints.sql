-- Migration: Add data integrity constraints and missing indexes
-- Purpose: Prevent duplicate OHLCV bars and improve query performance
-- Date: 2026-01-27

-- ============================================================================
-- 0. DEDUPLICATE OHLCV BARS (Required before adding UNIQUE constraint)
-- ============================================================================
-- Remove duplicate bars, keeping the one with the highest volume (most complete data)

DO $$
DECLARE
    deleted_count INTEGER := 0;
BEGIN
    -- Check if unique constraint already exists (skip dedup if so)
    IF EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'uq_ohlcv_bars_market_outcome_timestamp_timeframe'
    ) THEN
        RAISE NOTICE 'UNIQUE constraint exists, skipping deduplication';
        RETURN;
    END IF;
    
    -- Delete duplicate OHLCV bars, keeping the one with highest volume
    WITH duplicates AS (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY market_id, outcome_id, timestamp, timeframe 
                   ORDER BY volume DESC, id DESC
               ) as rn
        FROM ohlcv_bars
    )
    DELETE FROM ohlcv_bars 
    WHERE id IN (
        SELECT id FROM duplicates WHERE rn > 1
    );
    
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RAISE NOTICE 'Removed % duplicate OHLCV bars', deleted_count;
END $$;

-- ============================================================================
-- 1. UNIQUE CONSTRAINT ON OHLCV BARS
-- ============================================================================
-- Prevents duplicate bars for the same market/outcome/timestamp/timeframe combination
-- Uses IF NOT EXISTS pattern for idempotency

DO $$
BEGIN
    -- Check if unique constraint already exists
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'uq_ohlcv_bars_market_outcome_timestamp_timeframe'
    ) THEN
        -- Add unique constraint
        ALTER TABLE ohlcv_bars 
        ADD CONSTRAINT uq_ohlcv_bars_market_outcome_timestamp_timeframe 
        UNIQUE (market_id, outcome_id, timestamp, timeframe);
        
        RAISE NOTICE 'Added UNIQUE constraint on ohlcv_bars(market_id, outcome_id, timestamp, timeframe)';
    ELSE
        RAISE NOTICE 'UNIQUE constraint already exists on ohlcv_bars';
    END IF;
END $$;

-- ============================================================================
-- 2. UNIQUE CONSTRAINT ON ORDERBOOK SNAPSHOTS
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint 
        WHERE conname = 'uq_orderbook_snapshots_market_outcome_timestamp'
    ) THEN
        ALTER TABLE orderbook_snapshots 
        ADD CONSTRAINT uq_orderbook_snapshots_market_outcome_timestamp 
        UNIQUE (market_id, outcome_id, timestamp);
        
        RAISE NOTICE 'Added UNIQUE constraint on orderbook_snapshots(market_id, outcome_id, timestamp)';
    ELSE
        RAISE NOTICE 'UNIQUE constraint already exists on orderbook_snapshots';
    END IF;
END $$;

-- ============================================================================
-- 3. MISSING INDEXES FOR PERFORMANCE
-- ============================================================================

-- Index on outcomes.clob_token_id for API lookups
CREATE INDEX IF NOT EXISTS idx_outcomes_clob_token_id 
ON outcomes (clob_token_id) 
WHERE clob_token_id IS NOT NULL;

-- Index on markets.resolved_outcome_id for resolution queries
CREATE INDEX IF NOT EXISTS idx_markets_resolved_outcome_id 
ON markets (resolved_outcome_id) 
WHERE resolved_outcome_id IS NOT NULL;

-- Index on markets.resolution_date for time-range resolution queries
CREATE INDEX IF NOT EXISTS idx_markets_resolution_date 
ON markets (resolution_date) 
WHERE resolution_date IS NOT NULL;

-- Composite index for backtesting market selection
CREATE INDEX IF NOT EXISTS idx_markets_status_resolution_date 
ON markets (status, resolution_date) 
WHERE resolution_date IS NOT NULL;

-- Index on outcomes for market batch loading
CREATE INDEX IF NOT EXISTS idx_outcomes_market_id_clob 
ON outcomes (market_id, clob_token_id) 
WHERE clob_token_id IS NOT NULL;

-- ============================================================================
-- 4. VERIFY CONSTRAINTS
-- ============================================================================

DO $$
DECLARE
    constraint_count INTEGER;
    index_count INTEGER;
BEGIN
    -- Count unique constraints added
    SELECT COUNT(*) INTO constraint_count
    FROM pg_constraint 
    WHERE conname IN (
        'uq_ohlcv_bars_market_outcome_timestamp_timeframe',
        'uq_orderbook_snapshots_market_outcome_timestamp'
    );
    
    -- Count indexes added
    SELECT COUNT(*) INTO index_count
    FROM pg_indexes 
    WHERE indexname IN (
        'idx_outcomes_clob_token_id',
        'idx_markets_resolved_outcome_id',
        'idx_markets_resolution_date',
        'idx_markets_status_resolution_date',
        'idx_outcomes_market_id_clob'
    );
    
    RAISE NOTICE 'Migration complete: % unique constraints, % indexes', constraint_count, index_count;
END $$;
