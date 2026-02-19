-- Migration: 072_ensure_whale_activity_tiers.sql
-- Purpose: Ensure whale_activity_tiers table exists (repair for failed 069/071)
-- Date: 2026-02-19
--
-- This migration guarantees the whale_activity_tiers table exists.
-- Previous migrations may have been marked "applied" without creating the table.

-- Create table (idempotent)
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
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Add constraints if they don't exist (handled gracefully by IF NOT EXISTS or ON CONFLICT)
DO $$
BEGIN
    -- Check constraint for tier range
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.constraint_column_usage
        WHERE table_name = 'whale_activity_tiers' AND constraint_name = 'check_tier_range'
    ) THEN
        ALTER TABLE whale_activity_tiers
        ADD CONSTRAINT check_tier_range CHECK (current_tier BETWEEN 1 AND 3);
    END IF;
EXCEPTION WHEN duplicate_object THEN
    NULL;  -- Constraint already exists
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.constraint_column_usage
        WHERE table_name = 'whale_activity_tiers' AND constraint_name = 'check_tracking_status'
    ) THEN
        ALTER TABLE whale_activity_tiers
        ADD CONSTRAINT check_tracking_status CHECK (
            tracking_status IN ('pending', 'tracking', 'validated', 'inactive', 'removed')
        );
    END IF;
EXCEPTION WHEN duplicate_object THEN
    NULL;
END $$;

-- Create indexes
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

-- Initialize from existing data sources
DO $$
BEGIN
    -- From whale_position_snapshots
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'whale_position_snapshots') THEN
        INSERT INTO whale_activity_tiers (whale_address, current_tier, tracking_status, tracking_started_at)
        SELECT DISTINCT whale_address, 3, 'tracking', MIN(snapshot_timestamp)
        FROM whale_position_snapshots
        GROUP BY whale_address
        ON CONFLICT (whale_address) DO NOTHING;
    END IF;

    -- From curated_whales
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'curated_whales') THEN
        INSERT INTO whale_activity_tiers (whale_address, current_tier, tracking_status)
        SELECT wallet_address, 3, 'tracking'
        FROM curated_whales
        WHERE status = 'active'
        ON CONFLICT (whale_address) DO NOTHING;
    END IF;
END $$;

COMMENT ON TABLE whale_activity_tiers IS 'Tracks whale activity levels for tiered monitoring (2min/5min/15min)';

-- ============================================================================
-- Also ensure whale_derived_trades exists (from migration 070)
-- ============================================================================

CREATE TABLE IF NOT EXISTS whale_derived_trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    whale_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    trade_status VARCHAR(20) NOT NULL DEFAULT 'open',
    entry_timestamp TIMESTAMPTZ NOT NULL,
    entry_shares NUMERIC NOT NULL,
    entry_price NUMERIC,
    entry_value_usd NUMERIC NOT NULL,
    entry_snapshot_id UUID,
    exit_timestamp TIMESTAMPTZ,
    exit_shares NUMERIC,
    exit_price NUMERIC,
    exit_value_usd NUMERIC,
    exit_snapshot_id UUID,
    realized_pnl NUMERIC,
    return_pct NUMERIC,
    duration_hours NUMERIC,
    peak_value_usd NUMERIC,
    peak_unrealized_pnl NUMERIC,
    market_title TEXT,
    outcome_title TEXT,
    trader_tier VARCHAR(50),
    last_update_snapshot_id UUID,
    last_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Add constraints gracefully
DO $$
BEGIN
    ALTER TABLE whale_derived_trades
    ADD CONSTRAINT check_trade_status CHECK (trade_status IN ('open', 'closed'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$
BEGIN
    ALTER TABLE whale_derived_trades
    ADD CONSTRAINT check_shares_positive CHECK (entry_shares > 0);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$
BEGIN
    ALTER TABLE whale_derived_trades
    ADD CONSTRAINT unique_trade UNIQUE (whale_address, market_id, outcome_id, entry_timestamp);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- Indexes for whale_derived_trades
CREATE INDEX IF NOT EXISTS idx_derived_trades_whale
    ON whale_derived_trades(whale_address, entry_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_derived_trades_status
    ON whale_derived_trades(trade_status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_derived_trades_market
    ON whale_derived_trades(market_id, entry_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_derived_trades_open_whale
    ON whale_derived_trades(whale_address, market_id, outcome_id)
    WHERE trade_status = 'open';

CREATE INDEX IF NOT EXISTS idx_derived_trades_exit
    ON whale_derived_trades(exit_timestamp DESC)
    WHERE trade_status = 'closed';

CREATE INDEX IF NOT EXISTS idx_derived_trades_scoring
    ON whale_derived_trades(whale_address, trade_status, exit_timestamp DESC)
    WHERE trade_status = 'closed' AND realized_pnl IS NOT NULL;

-- Derivation state table
CREATE TABLE IF NOT EXISTS whale_trade_derivation_state (
    whale_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    last_processed_timestamp TIMESTAMPTZ NOT NULL,
    last_known_shares NUMERIC NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (whale_address, market_id, outcome_id)
);

CREATE INDEX IF NOT EXISTS idx_derivation_state_timestamp
    ON whale_trade_derivation_state(last_processed_timestamp DESC);

COMMENT ON TABLE whale_derived_trades IS 'Trades derived from whale position snapshots for accurate win rate calculations';
