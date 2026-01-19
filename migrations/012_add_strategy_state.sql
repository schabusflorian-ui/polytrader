-- Migration: Add strategy state persistence table
-- Description: Enables stateful strategies to persist their internal state

CREATE TABLE IF NOT EXISTS strategy_state (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(255) NOT NULL,
    strategy_version VARCHAR(50) NOT NULL,
    state_data JSONB NOT NULL,
    state_version VARCHAR(50) NOT NULL DEFAULT '1.0.0',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(strategy_name, strategy_version)
);

CREATE INDEX IF NOT EXISTS idx_strategy_state_name ON strategy_state (strategy_name);
CREATE INDEX IF NOT EXISTS idx_strategy_state_updated ON strategy_state (updated_at);

-- Add comment
COMMENT ON TABLE strategy_state IS 'Persistent state storage for stateful trading strategies';
COMMENT ON COLUMN strategy_state.state_data IS 'JSONB field containing strategy-specific state data';
COMMENT ON COLUMN strategy_state.state_version IS 'Version of state schema for migration support';
