-- Migration 034: Add latest_kalshi_data column for Kalshi price caching
-- This column stores the most recent Kalshi market data from DeltaBase

BEGIN;

-- Add latest_kalshi_data column to store Kalshi market data
ALTER TABLE cross_platform_markets
ADD COLUMN IF NOT EXISTS latest_kalshi_data JSONB;

-- Add index for markets with Kalshi data
CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_kalshi_data
    ON cross_platform_markets(platform, is_active)
    WHERE latest_kalshi_data IS NOT NULL;

-- Add comment
COMMENT ON COLUMN cross_platform_markets.latest_kalshi_data IS 
    'Latest Kalshi market data from DeltaBase (JSON with yes_price, no_price, volume, close_time, etc.)';

COMMIT;
