-- Migration 014: Add risk_controls table
-- 
-- Creates table for automated stop-loss, take-profit, and trailing stop functionality.
-- This enables the #1 most requested feature in the Polymarket ecosystem.

CREATE TABLE IF NOT EXISTS risk_controls (
    control_id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
    position_id TEXT NOT NULL,
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    control_type TEXT NOT NULL CHECK (control_type IN ('stop_loss', 'take_profit', 'trailing_stop', 'time_based_exit', 'portfolio_stop')),
    
    -- Trigger conditions
    trigger_price NUMERIC(20, 8),
    trigger_pnl_pct FLOAT,
    trailing_distance NUMERIC(20, 8),
    trailing_high_water_mark NUMERIC(20, 8),
    time_based_exit_at TIMESTAMPTZ,
    
    -- Status and lifecycle
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'triggered', 'cancelled', 'expired')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    triggered_at TIMESTAMPTZ,
    trigger_reason TEXT,
    exit_order_id TEXT,
    
    -- Additional metadata
    metadata JSONB,
    
    -- Constraints (no FK to positions since IDs might not match - soft reference)
    CONSTRAINT risk_controls_valid_trigger CHECK (
        trigger_price IS NOT NULL OR 
        trigger_pnl_pct IS NOT NULL OR 
        time_based_exit_at IS NOT NULL
    )
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_risk_controls_active ON risk_controls(status, position_id) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_risk_controls_position ON risk_controls(position_id);
CREATE INDEX IF NOT EXISTS idx_risk_controls_market ON risk_controls(market_id, outcome_id);
CREATE INDEX IF NOT EXISTS idx_risk_controls_type ON risk_controls(control_type);
CREATE INDEX IF NOT EXISTS idx_risk_controls_created ON risk_controls(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_risk_controls_triggered ON risk_controls(triggered_at DESC) WHERE triggered_at IS NOT NULL;

-- Comments for documentation
COMMENT ON TABLE risk_controls IS 'Automated risk controls for position management (stop-loss, take-profit, trailing stops)';
COMMENT ON COLUMN risk_controls.control_type IS 'Type of risk control: stop_loss, take_profit, trailing_stop, time_based_exit, portfolio_stop';
COMMENT ON COLUMN risk_controls.trigger_price IS 'Price at which to trigger exit (absolute price level)';
COMMENT ON COLUMN risk_controls.trigger_pnl_pct IS 'P&L percentage at which to trigger exit (e.g., -0.10 for 10% loss)';
COMMENT ON COLUMN risk_controls.trailing_distance IS 'Distance below high water mark for trailing stops';
COMMENT ON COLUMN risk_controls.trailing_high_water_mark IS 'Highest price reached since control creation (for trailing stops)';
COMMENT ON COLUMN risk_controls.status IS 'Control status: active (monitoring), triggered (executed), cancelled, expired';
