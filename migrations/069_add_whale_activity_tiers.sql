-- Migration: 069_add_whale_activity_tiers.sql
-- Purpose: Track whale activity levels for tiered monitoring
-- Date: 2026-02-19
--
-- Whale monitoring tiers:
-- - Tier 1 (HOT): 2 min interval - active in last 24h OR has open positions
-- - Tier 2 (WARM): 5 min interval - active in last 7 days
-- - Tier 3 (COLD): 15 min interval - all other curated whales
--
-- This table persists tier assignments for recovery after restarts.

CREATE TABLE IF NOT EXISTS whale_activity_tiers (
    whale_address VARCHAR(255) PRIMARY KEY,

    -- Current tier: 1=HOT (2min), 2=WARM (5min), 3=COLD (15min)
    current_tier INTEGER NOT NULL DEFAULT 3,

    -- Activity tracking
    last_activity_timestamp TIMESTAMPTZ,
    last_position_change_timestamp TIMESTAMPTZ,

    -- Position state
    has_open_positions BOOLEAN NOT NULL DEFAULT FALSE,
    open_position_count INTEGER NOT NULL DEFAULT 0,
    total_position_value_usd NUMERIC DEFAULT 0,

    -- Tier change tracking
    last_tier_change TIMESTAMPTZ DEFAULT NOW(),
    previous_tier INTEGER,

    -- Demotion tracking
    consecutive_inactive_checks INTEGER NOT NULL DEFAULT 0,

    -- Lifecycle status
    tracking_status VARCHAR(20) NOT NULL DEFAULT 'tracking',  -- 'pending', 'tracking', 'validated', 'inactive', 'removed'
    tracking_started_at TIMESTAMPTZ DEFAULT NOW(),
    last_quality_check_at TIMESTAMPTZ,
    removal_reason VARCHAR(100),

    -- Audit
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Constraints
    CONSTRAINT check_tier_range CHECK (current_tier BETWEEN 1 AND 3),
    CONSTRAINT check_tracking_status CHECK (
        tracking_status IN ('pending', 'tracking', 'validated', 'inactive', 'removed')
    )
);

-- Indexes for efficient tier queries

-- Get whales by tier (for scheduled monitoring)
CREATE INDEX IF NOT EXISTS idx_whale_tiers_tier
    ON whale_activity_tiers(current_tier, last_activity_timestamp DESC)
    WHERE tracking_status IN ('tracking', 'validated');

-- Get whales with open positions (always tier 1)
CREATE INDEX IF NOT EXISTS idx_whale_tiers_open_positions
    ON whale_activity_tiers(has_open_positions, current_tier)
    WHERE has_open_positions = TRUE;

-- Get whales by tracking status (for lifecycle management)
CREATE INDEX IF NOT EXISTS idx_whale_tiers_status
    ON whale_activity_tiers(tracking_status, last_activity_timestamp DESC);

-- Get whales due for demotion check
CREATE INDEX IF NOT EXISTS idx_whale_tiers_demotion
    ON whale_activity_tiers(current_tier, last_activity_timestamp)
    WHERE current_tier < 3 AND tracking_status = 'tracking';

-- Get whales ready for quality scoring
CREATE INDEX IF NOT EXISTS idx_whale_tiers_quality_check
    ON whale_activity_tiers(tracking_status, last_quality_check_at)
    WHERE tracking_status IN ('pending', 'tracking');

-- Comments for documentation
COMMENT ON TABLE whale_activity_tiers IS 'Tracks whale activity levels for tiered monitoring (2min/5min/15min)';
COMMENT ON COLUMN whale_activity_tiers.current_tier IS '1=HOT (2min), 2=WARM (5min), 3=COLD (15min)';
COMMENT ON COLUMN whale_activity_tiers.tracking_status IS 'Lifecycle state: pending→tracking→validated→inactive/removed';
COMMENT ON COLUMN whale_activity_tiers.consecutive_inactive_checks IS 'Counter for demotion logic - reset on activity';

-- Initialize existing curated whales as COLD tier (will be promoted on activity)
-- Note: This is a one-time initialization. New whales start in PENDING status.
-- Wrapped in DO block to handle case where whale_position_snapshots doesn't exist yet
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'whale_position_snapshots') THEN
        INSERT INTO whale_activity_tiers (whale_address, current_tier, tracking_status, tracking_started_at)
        SELECT DISTINCT whale_address, 3, 'tracking', MIN(snapshot_timestamp)
        FROM whale_position_snapshots
        GROUP BY whale_address
        ON CONFLICT (whale_address) DO NOTHING;
    END IF;
END $$;
