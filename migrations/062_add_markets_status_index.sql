-- Migration: Add index on markets.status for faster query performance
-- Date: 2026-02-09
-- Purpose: Fix market discovery timeout caused by slow query on status column

-- Add index on status column (used heavily in market discovery queries)
CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);

-- This index will dramatically improve performance of:
-- SELECT id, slug FROM markets WHERE status = 'open'
-- which was timing out (>120s) without the index
