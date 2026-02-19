-- Migration: 071_fix_whale_activity_tiers.sql
-- Purpose: Fix whale_activity_tiers table if migration 069 failed partially
-- Date: 2026-02-19
--
-- Issue: Migration 069 may have been marked as "applied" but the table wasn't
-- created because the INSERT from whale_position_snapshots failed silently.

-- Create table if it doesn't exist (idempotent)
CREATE TABLE IF NOT EXISTS whale_activity_tiers (
    whale_address VARCHAR(255) PRIMARY KEY,
    current_tier INTEGER NOT NULL DEFAULT 3,
    last_activity_timestamp TIMESTAMPTZ,
    last_position_change_timestamp TIMESTAMPTZ,
    has_open_positions BOOLEAN NOT NULL DEFAULT FALSE,
    open_position_count INTEGER NOT NULL DEFAULT 0,
    total_position_value_usd NUMERIC DEFAULT 0,
    last_tier_change TIMESTAMPTZ DEFAULT NOW(),
    previous_tier INTEGER,
    consecutive_inactive_checks INTEGER NOT NULL DEFAULT 0,
    tracking_status VARCHAR(20) NOT NULL DEFAULT 'tracking',
    tracking_started_at TIMESTAMPTZ DEFAULT NOW(),
    last_quality_check_at TIMESTAMPTZ,
    removal_reason VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT check_tier_range CHECK (current_tier BETWEEN 1 AND 3),
    CONSTRAINT check_tracking_status CHECK (
        tracking_status IN ('pending', 'tracking', 'validated', 'inactive', 'removed')
    )
);

-- Create indexes if they don't exist
CREATE INDEX IF NOT EXISTS idx_whale_tiers_tier
    ON whale_activity_tiers(current_tier, last_activity_timestamp DESC)
    WHERE tracking_status IN ('tracking', 'validated');

CREATE INDEX IF NOT EXISTS idx_whale_tiers_open_positions
    ON whale_activity_tiers(has_open_positions, current_tier)
    WHERE has_open_positions = TRUE;

CREATE INDEX IF NOT EXISTS idx_whale_tiers_status
    ON whale_activity_tiers(tracking_status, last_activity_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_whale_tiers_demotion
    ON whale_activity_tiers(current_tier, last_activity_timestamp)
    WHERE current_tier < 3 AND tracking_status = 'tracking';

CREATE INDEX IF NOT EXISTS idx_whale_tiers_quality_check
    ON whale_activity_tiers(tracking_status, last_quality_check_at)
    WHERE tracking_status IN ('pending', 'tracking');

-- Initialize from whale_position_snapshots if available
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

-- Also try to initialize from curated_whales if it exists
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'curated_whales') THEN
        INSERT INTO whale_activity_tiers (whale_address, current_tier, tracking_status)
        SELECT wallet_address, 3, 'tracking'
        FROM curated_whales
        WHERE status = 'active'
        ON CONFLICT (whale_address) DO NOTHING;
    END IF;
END $$;

COMMENT ON TABLE whale_activity_tiers IS 'Tracks whale activity levels for tiered monitoring (2min/5min/15min)';
