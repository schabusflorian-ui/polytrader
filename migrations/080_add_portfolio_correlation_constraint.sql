-- Migration 080: Add indexes for portfolio_correlations
--
-- Purpose: Add performance indexes for correlation lookups
--
-- Note: Constraint addition is handled by migration 081
--       (which also cleans up duplicate data and fixes wrong constraint)
--
-- Date: 2026-02-24
-- Related: DATABASE_CONNECTION_POOL_EXHAUSTION_ANALYSIS.md

BEGIN;

-- Add index to support efficient lookups by correlation strength
-- (Used by portfolio optimizer to find highly correlated positions)
CREATE INDEX IF NOT EXISTS idx_portfolio_correlations_strength
ON portfolio_correlations (ABS(correlation) DESC)
WHERE ABS(correlation) > 0.5;

-- Add index to support lookups by timestamp
-- (Used to find fresh correlations and clean up stale ones)
CREATE INDEX IF NOT EXISTS idx_portfolio_correlations_timestamp
ON portfolio_correlations (calculation_timestamp DESC);

COMMIT;
