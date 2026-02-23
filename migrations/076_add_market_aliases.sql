-- Migration 076: Add market_aliases table for scalable market identity resolution
-- One canonical markets.id per logical market; alternate IDs (event_id, condition_id, etc.)
-- stored as aliases so get(market_id) resolves to the same row.
-- Date: 2026-02-22

CREATE TABLE IF NOT EXISTS market_aliases (
    canonical_market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    alias_id VARCHAR(255) NOT NULL,
    alias_type VARCHAR(32),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (alias_id)
);

CREATE INDEX IF NOT EXISTS idx_market_aliases_canonical ON market_aliases(canonical_market_id);
COMMENT ON TABLE market_aliases IS 'Maps alternate market identifiers to canonical markets.id for get() resolution';

-- Backfill: existing markets with condition_id get (id, condition_id) as alias so get(condition_id) works
INSERT INTO market_aliases (canonical_market_id, alias_id, alias_type)
SELECT id, condition_id, 'condition_id'
FROM markets
WHERE condition_id IS NOT NULL AND condition_id != ''
ON CONFLICT (alias_id) DO NOTHING;
