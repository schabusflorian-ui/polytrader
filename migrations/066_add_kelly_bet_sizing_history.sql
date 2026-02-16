-- Migration 066: Add Kelly bet sizing history table
-- Tracks all Kelly calculations for debugging and analysis

-- Create table if it doesn't exist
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

-- Add indexes for efficient querying
CREATE INDEX IF NOT EXISTS idx_kelly_history_market_id ON kelly_bet_sizing_history(market_id);
CREATE INDEX IF NOT EXISTS idx_kelly_history_bet_id ON kelly_bet_sizing_history(bet_id);
CREATE INDEX IF NOT EXISTS idx_kelly_history_timestamp ON kelly_bet_sizing_history(timestamp DESC);

-- Add foreign key constraints (optional, may fail if markets/outcomes don't have all IDs)
-- Not adding foreign keys to avoid constraint violations during paper trading
-- ALTER TABLE kelly_bet_sizing_history ADD CONSTRAINT fk_kelly_market FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE;
-- ALTER TABLE kelly_bet_sizing_history ADD CONSTRAINT fk_kelly_outcome FOREIGN KEY (outcome_id) REFERENCES outcomes(id) ON DELETE CASCADE;

-- Record migration
INSERT INTO schema_migrations (version, applied_at)
SELECT '066_add_kelly_bet_sizing_history', NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM schema_migrations WHERE version = '066_add_kelly_bet_sizing_history'
);
