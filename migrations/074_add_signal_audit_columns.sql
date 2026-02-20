-- Migration 074: Add audit trail columns to unified_signals
-- These columns enable easy querying of signal composition without JSONB parsing.

-- Add new columns
ALTER TABLE unified_signals
ADD COLUMN IF NOT EXISTS num_contributing_sources INTEGER DEFAULT 1;

ALTER TABLE unified_signals
ADD COLUMN IF NOT EXISTS is_single_trusted_source BOOLEAN DEFAULT FALSE;

ALTER TABLE unified_signals
ADD COLUMN IF NOT EXISTS primary_source VARCHAR(255);

-- Create indexes for efficient querying
CREATE INDEX IF NOT EXISTS idx_unified_signals_source_count
ON unified_signals(num_contributing_sources);

CREATE INDEX IF NOT EXISTS idx_unified_signals_single_trusted
ON unified_signals(is_single_trusted_source)
WHERE is_single_trusted_source = TRUE;

CREATE INDEX IF NOT EXISTS idx_unified_signals_primary_source
ON unified_signals(primary_source);

-- Backfill existing data from JSONB columns
-- Note: This uses a CTE to calculate values from contributing_signals JSONB
UPDATE unified_signals
SET
    num_contributing_sources = COALESCE(
        (SELECT COUNT(*) FROM jsonb_object_keys(contributing_signals)),
        0
    ),
    is_single_trusted_source = (
        (SELECT COUNT(*) FROM jsonb_object_keys(contributing_signals)) = 1
        AND (
            contributing_signals ? 'whale_net_flow'
            OR contributing_signals ? 'insider_risk'
            OR contributing_signals ? 'orderbook_imbalance'
        )
    ),
    primary_source = (
        SELECT key
        FROM jsonb_each_text(contributing_signals)
        ORDER BY ABS(value::float) DESC
        LIMIT 1
    )
WHERE num_contributing_sources IS NULL OR primary_source IS NULL;
