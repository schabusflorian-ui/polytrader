-- Migration 091: Add index for market rotation queries
--
-- The signal pipeline now fetches "rotation" markets — recently-changed markets
-- outside the primary volume-ranked pool — to ensure all open markets get
-- evaluated over time. This query uses ORDER BY updated_at DESC with a
-- WHERE status = 'open' filter.
--
-- Note: Cannot use CONCURRENTLY because the migration runner executes
-- within a transaction block. Brief table lock during creation is acceptable.

CREATE INDEX IF NOT EXISTS idx_markets_status_updated
ON markets(status, updated_at DESC);
