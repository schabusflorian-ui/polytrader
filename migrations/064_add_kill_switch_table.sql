-- Migration 064: Kill Switch Table
-- Emergency stop mechanism for immediate trading halt
--
-- Purpose: Provide immediate emergency stop capability for trading operations
-- Check frequency: Every 10 seconds by trading loop
-- Activation: CLI command or automated trigger (reconciliation mismatch, critical error)

-- ============================================================================
-- Kill Switch State Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS kill_switch_state (
    id SERIAL PRIMARY KEY,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,

    -- Activation details
    activated_at TIMESTAMPTZ,
    activated_by TEXT,  -- 'manual', 'reconciliation', 'staleness', 'error'
    activation_reason TEXT,

    -- Deactivation details
    deactivated_at TIMESTAMPTZ,
    deactivated_by TEXT,

    -- Actions taken
    signal_generation_stopped BOOLEAN DEFAULT FALSE,
    pending_orders_cancelled BOOLEAN DEFAULT FALSE,
    positions_closed BOOLEAN DEFAULT FALSE,  -- Optional: close all positions

    -- Metadata
    metadata JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Only keep one row (singleton pattern)
CREATE UNIQUE INDEX idx_kill_switch_singleton ON kill_switch_state((id IS NOT NULL)) WHERE id = 1;

-- Insert default inactive state
INSERT INTO kill_switch_state (id, is_active, created_at, updated_at)
VALUES (1, FALSE, NOW(), NOW())
ON CONFLICT (id) DO NOTHING;

-- ============================================================================
-- Kill Switch History (Audit Trail)
-- ============================================================================
CREATE TABLE IF NOT EXISTS kill_switch_history (
    id SERIAL PRIMARY KEY,
    event_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type TEXT NOT NULL CHECK (event_type IN ('activated', 'deactivated', 'checked', 'triggered')),

    -- Who/what triggered it
    triggered_by TEXT NOT NULL,  -- 'cli', 'reconciliation', 'staleness', 'system'
    reason TEXT,

    -- State change
    old_state BOOLEAN,
    new_state BOOLEAN,

    -- Actions taken
    actions_taken TEXT[],

    -- Context
    metadata JSONB
);

CREATE INDEX idx_kill_switch_history_time ON kill_switch_history(event_time DESC);
CREATE INDEX idx_kill_switch_history_type ON kill_switch_history(event_type);
CREATE INDEX idx_kill_switch_history_trigger ON kill_switch_history(triggered_by);

-- ============================================================================
-- Update Trigger for kill_switch_state
-- ============================================================================
CREATE OR REPLACE FUNCTION update_kill_switch_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_kill_switch_state_updated_at
    BEFORE UPDATE ON kill_switch_state
    FOR EACH ROW
    EXECUTE FUNCTION update_kill_switch_updated_at();

-- ============================================================================
-- Helper Function: Check Kill Switch Status
-- ============================================================================
CREATE OR REPLACE FUNCTION is_kill_switch_active()
RETURNS BOOLEAN AS $$
DECLARE
    active BOOLEAN;
BEGIN
    SELECT is_active INTO active
    FROM kill_switch_state
    WHERE id = 1;

    RETURN COALESCE(active, FALSE);
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION is_kill_switch_active() IS
'Fast check if kill switch is currently active. Returns FALSE if row does not exist.';

-- ============================================================================
-- Migration Complete
-- ============================================================================
