-- Migration 095: Fix partial index on positions table
-- Reason: Migration 079 created a partial index with WHERE status = 'open',
-- but the positions table has no 'status' column. That CREATE INDEX would
-- have failed on production, so the index was never created.
-- This migration drops any remnant and creates the correct index.

-- Drop the old (potentially broken) index if it somehow exists
DROP INDEX IF EXISTS idx_positions_outcome_active;

-- Create the correct partial index using quantity != 0 for open positions
CREATE INDEX IF NOT EXISTS idx_positions_outcome_active
    ON positions(outcome_id)
    WHERE quantity != 0;
