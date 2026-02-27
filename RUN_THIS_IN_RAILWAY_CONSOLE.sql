-- ========================================================================
-- MIGRATION 085: Add Kill Switch Action Tracking Columns
-- ========================================================================
--
-- INSTRUCTIONS:
-- 1. Go to Railway dashboard: https://railway.app/
-- 2. Select project: sublime-learning
-- 3. Select your PostgreSQL service
-- 4. Click "Data" tab
-- 5. Click "Query" button
-- 6. Copy and paste the SQL below
-- 7. Click "Execute" or press Cmd+Enter
--
-- This migration is IDEMPOTENT - safe to run multiple times
-- ========================================================================

-- Add action tracking columns to kill_switch_state table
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

-- Add comments explaining the columns
COMMENT ON COLUMN kill_switch_state.signal_generation_stopped IS
'TRUE when signal generation has been stopped by kill switch';

COMMENT ON COLUMN kill_switch_state.pending_orders_cancelled IS
'TRUE when all pending orders have been cancelled by kill switch';

COMMENT ON COLUMN kill_switch_state.positions_closed IS
'TRUE when positions have been closed by kill switch (manual action only)';

COMMENT ON COLUMN kill_switch_state.should_close_positions IS
'TRUE if kill switch should close positions (requires manual authorization)';

-- Record this migration as applied
INSERT INTO _migrations (filename, status)
VALUES ('085_add_kill_switch_action_columns.sql', 'applied')
ON CONFLICT (filename) DO UPDATE SET status = 'applied';

-- ========================================================================
-- SUCCESS MESSAGE
-- ========================================================================
-- If you see this message without errors, the migration was successful!
--
-- Next steps:
-- 1. Run validation: railway run bash scripts/validate_phase1_production.sh
-- 2. Monitor production: railway run python3 scripts/monitor_phase1_production.py --once
-- ========================================================================

SELECT '✅ Migration 085 applied successfully!' as status;
