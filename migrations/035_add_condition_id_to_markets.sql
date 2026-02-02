-- Migration: Add condition_id column to markets table
-- Description: Adds condition_id column to store Ethereum addresses (condition IDs) for OHLCV data matching
-- Date: 2025-01-25
-- 
-- Problem: Markets use numeric IDs from Gamma API, but OHLCV bars use Ethereum addresses (condition IDs).
-- This column enables mapping between numeric market IDs and condition IDs for data collection.
--
-- This migration is idempotent and safe to re-run.

-- Add condition_id column if it doesn't exist
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 
        FROM information_schema.columns 
        WHERE table_name = 'markets' 
        AND column_name = 'condition_id'
    ) THEN
        ALTER TABLE markets 
        ADD COLUMN condition_id VARCHAR(255);
        
        -- Create index for fast lookups (condition_id is used frequently for OHLCV matching)
        CREATE INDEX IF NOT EXISTS idx_markets_condition_id ON markets(condition_id);
        
        RAISE NOTICE 'Added condition_id column and index to markets table';
    ELSE
        RAISE NOTICE 'condition_id column already exists in markets table';
    END IF;
END $$;

-- Add comment to document the column purpose
COMMENT ON COLUMN markets.condition_id IS 'Ethereum address (condition ID) from Gamma API for OHLCV data matching. Maps numeric market.id to conditionId used in trades/OHLCV bars.';
