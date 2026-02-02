-- Migration: Add whale position snapshots for historical tracking
-- Purpose: Store point-in-time whale positions for historical analysis and backtesting
-- Date: 2026-01-19

-- Table: whale_position_snapshots
-- Stores historical snapshots of whale positions taken at regular intervals (every 6 hours)
CREATE TABLE whale_position_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    snapshot_timestamp TIMESTAMPTZ NOT NULL,
    trader_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    
    -- Position details
    shares NUMERIC NOT NULL,
    entry_price NUMERIC,
    current_price NUMERIC NOT NULL,
    position_value_usd NUMERIC NOT NULL,
    unrealized_pnl NUMERIC,
    
    -- Context metadata
    trader_tier VARCHAR(50),  -- 'whale', 'profitable', 'active'
    market_title TEXT,
    outcome_title TEXT,
    
    -- Audit
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Ensure one snapshot per trader/market/outcome at each timestamp
    CONSTRAINT unique_snapshot UNIQUE (snapshot_timestamp, trader_address, market_id, outcome_id)
);

-- Indexes for efficient queries

-- Query by timestamp (for time-series analysis)
CREATE INDEX idx_whale_snapshots_timestamp ON whale_position_snapshots(snapshot_timestamp DESC);

-- Query by trader (for trader-specific history)
CREATE INDEX idx_whale_snapshots_trader ON whale_position_snapshots(trader_address, snapshot_timestamp DESC);

-- Query by market (for market-specific whale activity)
CREATE INDEX idx_whale_snapshots_market ON whale_position_snapshots(market_id, snapshot_timestamp DESC);

-- Query by market and outcome (most common query pattern)
CREATE INDEX idx_whale_snapshots_market_outcome ON whale_position_snapshots(market_id, outcome_id, snapshot_timestamp DESC);

-- Query by trader tier (for filtering by whale quality)
CREATE INDEX idx_whale_snapshots_tier ON whale_position_snapshots(trader_tier, snapshot_timestamp DESC);

-- Composite index for factor calculation queries (trader tier + market + time range)
CREATE INDEX idx_whale_snapshots_factor_calc ON whale_position_snapshots(trader_tier, market_id, snapshot_timestamp DESC)
WHERE trader_tier IN ('whale', 'profitable');

-- Comments for documentation
COMMENT ON TABLE whale_position_snapshots IS 'Historical snapshots of whale positions taken every 6 hours for backtesting and factor analysis';
COMMENT ON COLUMN whale_position_snapshots.snapshot_timestamp IS 'Time when snapshot was taken (rounded to 6-hour intervals)';
COMMENT ON COLUMN whale_position_snapshots.trader_address IS 'Blockchain address of the trader';
COMMENT ON COLUMN whale_position_snapshots.shares IS 'Number of outcome tokens held';
COMMENT ON COLUMN whale_position_snapshots.position_value_usd IS 'Current value of position in USD';
COMMENT ON COLUMN whale_position_snapshots.unrealized_pnl IS 'Unrealized profit/loss at snapshot time';
COMMENT ON COLUMN whale_position_snapshots.trader_tier IS 'Classification: whale (>$50k volume), profitable (>60% win rate), active (>10 trades)';
