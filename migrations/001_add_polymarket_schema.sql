-- Migration: Add Polymarket schema
-- Description: Creates tables for Polymarket markets, outcomes, and orderbook data
-- Date: 2024-01-16

-- Create market_categories table
CREATE TABLE IF NOT EXISTS market_categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE NOT NULL,
    slug VARCHAR(255) UNIQUE,
    description TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Create markets table
CREATE TABLE IF NOT EXISTS markets (
    id VARCHAR(255) PRIMARY KEY,  -- Polymarket market ID
    slug VARCHAR(255) UNIQUE,
    question TEXT NOT NULL,
    description TEXT,
    category VARCHAR(255),
    status VARCHAR(50) NOT NULL DEFAULT 'open',  -- 'open', 'closed', 'resolved'
    market_type VARCHAR(50),  -- 'binary', 'scalar', 'multi'
    start_date TIMESTAMP,
    end_date TIMESTAMP,
    resolution_date TIMESTAMP,
    resolved_outcome_id VARCHAR(255),  -- FK to outcomes
    volume_total DECIMAL(20, 8) DEFAULT 0,
    volume_24h DECIMAL(20, 8) DEFAULT 0,
    liquidity DECIMAL(20, 8) DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Create outcomes table
CREATE TABLE IF NOT EXISTS outcomes (
    id VARCHAR(255) PRIMARY KEY,  -- Polymarket outcome ID
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,  -- 'YES', 'NO', or option name
    clob_token_id VARCHAR(255),  -- Token ID for CLOB API
    price DECIMAL(5, 4) DEFAULT 0,  -- Current price (0.0000 to 1.0000)
    resolved_price DECIMAL(5, 4),  -- Final price after resolution (0 or 1)
    is_winning BOOLEAN,  -- True if this outcome won
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(market_id, name)
);

-- Create orderbook_snapshots table
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) NOT NULL REFERENCES outcomes(id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,
    best_bid_price DECIMAL(5, 4),
    best_bid_size DECIMAL(20, 8),
    best_ask_price DECIMAL(5, 4),
    best_ask_size DECIMAL(20, 8),
    midpoint DECIMAL(5, 4),
    spread DECIMAL(5, 4),
    bids JSONB,  -- Full orderbook bids
    asks JSONB,  -- Full orderbook asks
    created_at TIMESTAMP DEFAULT NOW()
);

-- Create market_resolutions table (audit trail)
CREATE TABLE IF NOT EXISTS market_resolutions (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    resolved_outcome_id VARCHAR(255) NOT NULL REFERENCES outcomes(id) ON DELETE CASCADE,
    resolution_source VARCHAR(50),  -- 'api', 'subgraph', 'manual'
    resolution_timestamp TIMESTAMP NOT NULL,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Create indexes for performance
CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);
CREATE INDEX IF NOT EXISTS idx_markets_category ON markets(category);
CREATE INDEX IF NOT EXISTS idx_markets_end_date ON markets(end_date);
CREATE INDEX IF NOT EXISTS idx_outcomes_market_id ON outcomes(market_id);
CREATE INDEX IF NOT EXISTS idx_outcomes_price ON outcomes(price);
CREATE INDEX IF NOT EXISTS idx_orderbook_snapshots_market_outcome ON orderbook_snapshots(market_id, outcome_id);
CREATE INDEX IF NOT EXISTS idx_orderbook_snapshots_timestamp ON orderbook_snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_market_resolutions_market_id ON market_resolutions(market_id);

-- Add comments for documentation
COMMENT ON TABLE markets IS 'Polymarket prediction markets/events';
COMMENT ON TABLE outcomes IS 'Market outcomes (YES/NO or options) with prices';
COMMENT ON TABLE orderbook_snapshots IS 'Point-in-time orderbook snapshots for market outcomes';
COMMENT ON TABLE market_resolutions IS 'Audit trail of market resolutions';
COMMENT ON TABLE market_categories IS 'Market categories for organization';
