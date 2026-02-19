-- Migration: Add signal deduplication constraint
-- Date: 2026-02-19
-- Description: Adds signal_bucket column and unique constraint for signal deduplication
-- Purpose: Reduce signal volume by ~70-80% by preventing duplicate signals within 5-minute windows

-- Step 1: Add bucket column for time-based deduplication
ALTER TABLE signals
ADD COLUMN IF NOT EXISTS signal_bucket TIMESTAMP WITH TIME ZONE;

-- Step 2: Backfill existing signals (compute 5-minute bucket from timestamp)
-- The bucket is the timestamp floored to the nearest 5-minute boundary
UPDATE signals
SET signal_bucket = date_trunc('minute', timestamp) -
    (EXTRACT(MINUTE FROM timestamp)::int % 5) * INTERVAL '1 minute'
WHERE signal_bucket IS NULL;

-- Step 3: Remove duplicates before adding constraint (keep latest per bucket)
-- This ensures the unique constraint can be added without conflicts
WITH ranked AS (
    SELECT id,
           ROW_NUMBER() OVER (
               PARTITION BY market_id, outcome_id, source, signal_bucket
               ORDER BY timestamp DESC
           ) as rn
    FROM signals
    WHERE market_id IS NOT NULL  -- Only for Polymarket signals
)
DELETE FROM signals WHERE id IN (
    SELECT id FROM ranked WHERE rn > 1
);

-- Step 4: Make column NOT NULL after backfill
ALTER TABLE signals
ALTER COLUMN signal_bucket SET NOT NULL;

-- Step 5: Add unique constraint for deduplication
-- Allows one signal per market/outcome/source per 5-minute bucket
ALTER TABLE signals
ADD CONSTRAINT uq_signals_market_outcome_source_bucket
UNIQUE (market_id, outcome_id, source, signal_bucket);

-- Step 6: Add index for efficient bucket lookups
CREATE INDEX IF NOT EXISTS idx_signals_bucket
ON signals(signal_bucket DESC);

-- Step 7: Add composite index for recent signal lookups by market/source
CREATE INDEX IF NOT EXISTS idx_signals_market_source_bucket
ON signals(market_id, source, signal_bucket DESC);

-- Add comments for documentation
COMMENT ON COLUMN signals.signal_bucket IS '5-minute time bucket for deduplication (configurable via signal_dedup_bucket_minutes)';
COMMENT ON CONSTRAINT uq_signals_market_outcome_source_bucket ON signals IS
    'Ensures one signal per market/outcome/source per time bucket to prevent duplicate signals';
