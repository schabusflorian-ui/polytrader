-- Migration 008: Trade Outcomes for Agent 12 IC Analysis
-- 
-- Creates table to store trade outcomes for IC (Information Coefficient) calculation.
-- Each outcome links a signal to its realized return, enabling strategy validation.

CREATE TABLE IF NOT EXISTS trade_outcomes (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    strategy_name VARCHAR(255) NOT NULL,
    signal_timestamp TIMESTAMP NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL,
    exit_price NUMERIC(20, 8) NOT NULL,
    return_pct NUMERIC(10, 6) NOT NULL,
    pnl NUMERIC(20, 8) NOT NULL,
    exit_timestamp TIMESTAMP NOT NULL,
    position_size NUMERIC(20, 8),
    signal_strength NUMERIC(10, 6),  -- Original signal strength for IC correlation
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- Indexes for efficient queries
    CONSTRAINT idx_outcomes_strategy_time UNIQUE (strategy_name, exit_timestamp, market_id)
);

CREATE INDEX IF NOT EXISTS idx_outcomes_strategy ON trade_outcomes(strategy_name, exit_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_outcomes_market ON trade_outcomes(market_id, exit_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_outcomes_signal ON trade_outcomes(market_id, signal_timestamp);
CREATE INDEX IF NOT EXISTS idx_outcomes_created ON trade_outcomes(created_at DESC);

-- Add comment
COMMENT ON TABLE trade_outcomes IS 'Trade outcomes for IC analysis (Agent 12) - links signals to realized returns';
COMMENT ON COLUMN trade_outcomes.return_pct IS 'Return as percentage: (exit_price - entry_price) / entry_price';
COMMENT ON COLUMN trade_outcomes.signal_strength IS 'Original signal strength for correlation with return';

-- Migration metadata
INSERT INTO schema_migrations (version, description, applied_at) 
VALUES (8, 'Add trade_outcomes table for IC analysis', CURRENT_TIMESTAMP)
ON CONFLICT (version) DO NOTHING;
