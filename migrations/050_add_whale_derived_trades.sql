-- Migration: 050_add_whale_derived_trades.sql
-- Purpose: Store derived trade history from position snapshots
-- Date: 2026-02-19
--
-- This table stores trades derived by comparing consecutive whale position
-- snapshots. When a position appears, it's a trade entry. When it disappears,
-- it's a trade exit. This enables accurate win rate and Sharpe calculations
-- based on resolved trades rather than unrealized P&L.

CREATE TABLE IF NOT EXISTS whale_derived_trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Trade identification
    whale_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,

    -- Trade lifecycle
    trade_status VARCHAR(20) NOT NULL DEFAULT 'open',  -- 'open', 'closed'

    -- Entry details (captured when position first appears)
    entry_timestamp TIMESTAMPTZ NOT NULL,
    entry_shares NUMERIC NOT NULL,
    entry_price NUMERIC,
    entry_value_usd NUMERIC NOT NULL,
    entry_snapshot_id UUID,  -- Reference to source snapshot

    -- Exit details (captured when position disappears or closes)
    exit_timestamp TIMESTAMPTZ,
    exit_shares NUMERIC,
    exit_price NUMERIC,
    exit_value_usd NUMERIC,
    exit_snapshot_id UUID,  -- Reference to source snapshot

    -- Calculated P&L (only set when trade closes)
    realized_pnl NUMERIC,
    return_pct NUMERIC,

    -- Trade metrics
    duration_hours NUMERIC,

    -- Peak tracking for drawdown analysis
    peak_value_usd NUMERIC,
    peak_unrealized_pnl NUMERIC,

    -- Context metadata (copied from snapshots)
    market_title TEXT,
    outcome_title TEXT,
    trader_tier VARCHAR(50),

    -- Derivation metadata
    last_update_snapshot_id UUID,
    last_updated_at TIMESTAMPTZ,

    -- Audit
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Constraints
    CONSTRAINT check_trade_status CHECK (trade_status IN ('open', 'closed')),
    CONSTRAINT check_shares_positive CHECK (entry_shares > 0),
    CONSTRAINT unique_trade UNIQUE (whale_address, market_id, outcome_id, entry_timestamp)
);

-- Indexes for efficient queries

-- Query by whale (most common: get whale's trade history)
CREATE INDEX IF NOT EXISTS idx_derived_trades_whale
    ON whale_derived_trades(whale_address, entry_timestamp DESC);

-- Query by status (for finding open positions to update)
CREATE INDEX IF NOT EXISTS idx_derived_trades_status
    ON whale_derived_trades(trade_status, updated_at DESC);

-- Query by market (for market-specific analysis)
CREATE INDEX IF NOT EXISTS idx_derived_trades_market
    ON whale_derived_trades(market_id, entry_timestamp DESC);

-- Query open trades for a whale (for fast lookups during derivation)
CREATE INDEX IF NOT EXISTS idx_derived_trades_open_whale
    ON whale_derived_trades(whale_address, market_id, outcome_id)
    WHERE trade_status = 'open';

-- Query by exit timestamp (for calculating recent performance)
CREATE INDEX IF NOT EXISTS idx_derived_trades_exit
    ON whale_derived_trades(exit_timestamp DESC)
    WHERE trade_status = 'closed';

-- Query for quality scoring (closed trades with P&L)
CREATE INDEX IF NOT EXISTS idx_derived_trades_scoring
    ON whale_derived_trades(whale_address, trade_status, exit_timestamp DESC)
    WHERE trade_status = 'closed' AND realized_pnl IS NOT NULL;

-- Comments for documentation
COMMENT ON TABLE whale_derived_trades IS 'Trades derived from whale position snapshots for accurate win rate and Sharpe calculations';
COMMENT ON COLUMN whale_derived_trades.trade_status IS 'open = position still held, closed = position exited';
COMMENT ON COLUMN whale_derived_trades.entry_timestamp IS 'Timestamp when position first appeared in snapshots';
COMMENT ON COLUMN whale_derived_trades.exit_timestamp IS 'Timestamp when position disappeared from snapshots';
COMMENT ON COLUMN whale_derived_trades.realized_pnl IS 'Actual P&L calculated at trade close: exit_value - entry_value';
COMMENT ON COLUMN whale_derived_trades.duration_hours IS 'Actual hold duration: exit_timestamp - entry_timestamp';

-- Table for tracking derivation state (for incremental processing)
CREATE TABLE IF NOT EXISTS whale_trade_derivation_state (
    whale_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,

    -- Last processed snapshot
    last_processed_timestamp TIMESTAMPTZ NOT NULL,
    last_known_shares NUMERIC NOT NULL DEFAULT 0,

    -- Audit
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (whale_address, market_id, outcome_id)
);

CREATE INDEX IF NOT EXISTS idx_derivation_state_timestamp
    ON whale_trade_derivation_state(last_processed_timestamp DESC);

COMMENT ON TABLE whale_trade_derivation_state IS 'Tracks last processed snapshot for each whale/market/outcome for incremental derivation';
