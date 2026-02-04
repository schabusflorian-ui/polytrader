-- Migration: Add strategy lifecycle tracking table
-- Purpose: Track ALL strategy lifecycle events including failures for survivorship bias prevention
-- Date: 2026-02-03

-- Strategy lifecycle events table
CREATE TABLE IF NOT EXISTS strategy_lifecycle_events (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    strategy_version VARCHAR(50),
    event_type VARCHAR(50) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    success BOOLEAN NOT NULL DEFAULT TRUE,
    
    -- Error details (for failures)
    error_message TEXT,
    error_type VARCHAR(255),
    
    -- Performance metrics (for backtest/execution completions)
    sharpe_ratio DOUBLE PRECISION,
    total_return DOUBLE PRECISION,
    win_rate DOUBLE PRECISION,
    total_trades INTEGER,
    
    -- Metadata (JSON)
    metadata_json TEXT,
    
    -- Who/what triggered this event
    triggered_by VARCHAR(255)
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_lifecycle_strategy_name 
    ON strategy_lifecycle_events(strategy_name);

CREATE INDEX IF NOT EXISTS idx_lifecycle_event_type 
    ON strategy_lifecycle_events(event_type);

CREATE INDEX IF NOT EXISTS idx_lifecycle_timestamp 
    ON strategy_lifecycle_events(timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_lifecycle_success 
    ON strategy_lifecycle_events(success);

-- Composite index for strategy + time queries
CREATE INDEX IF NOT EXISTS idx_lifecycle_strategy_time 
    ON strategy_lifecycle_events(strategy_name, timestamp DESC);

-- Index for failure analysis
CREATE INDEX IF NOT EXISTS idx_lifecycle_failures 
    ON strategy_lifecycle_events(event_type, success) 
    WHERE success = FALSE;

-- Comment on table
COMMENT ON TABLE strategy_lifecycle_events IS 
    'Tracks complete strategy lifecycle (registration, backtest, execution, retirement) including failures for survivorship bias prevention';

-- Event types reference:
-- REGISTERED, REGISTRATION_FAILED, UNREGISTERED
-- BACKTEST_STARTED, BACKTEST_COMPLETED, BACKTEST_FAILED
-- EXECUTION_STARTED, EXECUTION_COMPLETED, EXECUTION_FAILED
-- VALIDATION_PASSED, VALIDATION_FAILED
-- DEPLOYED_LIVE, DEPLOYED_PAPER, RETIRED
