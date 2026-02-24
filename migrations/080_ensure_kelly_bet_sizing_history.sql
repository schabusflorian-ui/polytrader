-- Migration 080: Ensure kelly_bet_sizing_history table exists
-- This is a fix for migration 066 which may have been marked as applied
-- but failed to create the table due to schema_migrations INSERT error.
--
-- This migration is idempotent and safe to run even if table already exists.

-- Create table if it doesn't exist (idempotent)
CREATE TABLE IF NOT EXISTS kelly_bet_sizing_history (
    id SERIAL PRIMARY KEY,
    bet_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),

    -- Inputs
    raw_probability NUMERIC(5, 4) NOT NULL,
    calibrated_probability NUMERIC(5, 4) NOT NULL,
    uncertainty NUMERIC(5, 4) NOT NULL,
    strategy_confidence NUMERIC(3, 2) NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL,
    account_equity NUMERIC(20, 8) NOT NULL,

    -- Outputs
    kelly_fraction_full NUMERIC(5, 4) NOT NULL,
    kelly_fraction_scaled NUMERIC(5, 4) NOT NULL,
    kelly_fraction_final NUMERIC(5, 4) NOT NULL,
    recommended_size NUMERIC(20, 8) NOT NULL,

    -- Additional data
    calculation_method VARCHAR(50) NOT NULL,
    risk_metrics JSONB,
    warnings JSONB,
    calibration_method VARCHAR(50)
);

-- Add indexes for efficient querying (idempotent)
CREATE INDEX IF NOT EXISTS idx_kelly_history_market_id ON kelly_bet_sizing_history(market_id);
CREATE INDEX IF NOT EXISTS idx_kelly_history_bet_id ON kelly_bet_sizing_history(bet_id);
CREATE INDEX IF NOT EXISTS idx_kelly_history_timestamp ON kelly_bet_sizing_history(timestamp DESC);

-- Log success
DO $$
BEGIN
    RAISE NOTICE 'Migration 080: Ensured kelly_bet_sizing_history table exists';
    RAISE NOTICE 'This fixes missing table from migration 066 that was marked applied but failed';
END $$;
