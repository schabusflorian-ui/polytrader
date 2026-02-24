-- Migration 085: Add action tracking columns to kill_switch_state table
-- These columns track which actions have been taken when kill switch is activated

-- Add columns to track actions taken (if they don't already exist)
DO $$
BEGIN
    -- Add signal_generation_stopped column
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kill_switch_state'
        AND column_name = 'signal_generation_stopped'
    ) THEN
        ALTER TABLE kill_switch_state
        ADD COLUMN signal_generation_stopped BOOLEAN DEFAULT FALSE NOT NULL;
    END IF;

    -- Add pending_orders_cancelled column
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kill_switch_state'
        AND column_name = 'pending_orders_cancelled'
    ) THEN
        ALTER TABLE kill_switch_state
        ADD COLUMN pending_orders_cancelled BOOLEAN DEFAULT FALSE NOT NULL;
    END IF;

    -- Add positions_closed column
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kill_switch_state'
        AND column_name = 'positions_closed'
    ) THEN
        ALTER TABLE kill_switch_state
        ADD COLUMN positions_closed BOOLEAN DEFAULT FALSE NOT NULL;
    END IF;

    -- Add should_close_positions column (user preference)
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'kill_switch_state'
        AND column_name = 'should_close_positions'
    ) THEN
        ALTER TABLE kill_switch_state
        ADD COLUMN should_close_positions BOOLEAN DEFAULT FALSE NOT NULL;
    END IF;
END $$;

-- Add comment explaining the columns
COMMENT ON COLUMN kill_switch_state.signal_generation_stopped IS
'TRUE when signal generation has been stopped by kill switch';

COMMENT ON COLUMN kill_switch_state.pending_orders_cancelled IS
'TRUE when all pending orders have been cancelled by kill switch';

COMMENT ON COLUMN kill_switch_state.positions_closed IS
'TRUE when positions have been closed by kill switch (manual action only)';

COMMENT ON COLUMN kill_switch_state.should_close_positions IS
'TRUE if kill switch should close positions (requires manual authorization)';
