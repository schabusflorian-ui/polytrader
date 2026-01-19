-- Migration 033: Add Opportunity Snapshots Table
-- For storing detected opportunities for ML training and analysis

BEGIN;

-- ============================================
-- CREATE OPPORTUNITY SNAPSHOTS TABLE
-- ============================================

CREATE TABLE IF NOT EXISTS opportunity_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    market_match_id TEXT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    
    -- Strategy classification
    strategy_type TEXT NOT NULL CHECK (strategy_type IN ('signal_only', 'hybrid', 'true_arbitrage', 'skip')),
    
    -- Prices
    polymarket_price NUMERIC(5, 4) NOT NULL CHECK (polymarket_price >= 0 AND polymarket_price <= 1),
    kalshi_price NUMERIC(5, 4) NOT NULL CHECK (kalshi_price >= 0 AND kalshi_price <= 1),
    price_differential NUMERIC(5, 4) NOT NULL,
    
    -- Market conditions
    poly_volume_24h NUMERIC(20, 8),
    kalshi_volume_24h NUMERIC(20, 8),
    poly_spread NUMERIC(5, 4),
    kalshi_spread NUMERIC(5, 4),
    
    -- Additional context
    metadata JSONB,
    
    -- Tracking
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================
-- CREATE INDEXES
-- ============================================

-- Index for time-series queries
CREATE INDEX IF NOT EXISTS idx_opp_snapshots_timestamp
    ON opportunity_snapshots(timestamp DESC);

-- Index for market lookup
CREATE INDEX IF NOT EXISTS idx_opp_snapshots_market
    ON opportunity_snapshots(market_match_id, timestamp DESC);

-- Index for strategy analysis
CREATE INDEX IF NOT EXISTS idx_opp_snapshots_strategy
    ON opportunity_snapshots(strategy_type, timestamp DESC);

-- Index for large differentials (simplified)
CREATE INDEX IF NOT EXISTS idx_opp_snapshots_large_diffs
    ON opportunity_snapshots(price_differential DESC, timestamp DESC)
    WHERE price_differential >= 0.15 OR price_differential <= -0.15;

-- Convert to hypertable for time-series optimization (if TimescaleDB available)
DO $$
BEGIN
    PERFORM create_hypertable(
        'opportunity_snapshots',
        'timestamp',
        if_not_exists => TRUE,
        migrate_data => TRUE
    );
EXCEPTION
    WHEN undefined_function THEN
        RAISE NOTICE 'TimescaleDB not available, skipping hypertable creation';
END$$;

-- ============================================
-- ADD COMMENTS FOR DOCUMENTATION
-- ============================================

COMMENT ON TABLE opportunity_snapshots IS 'Snapshots of detected arbitrage opportunities for ML training and analysis';

COMMENT ON COLUMN opportunity_snapshots.market_match_id IS 'Reference to cross_platform_markets';
COMMENT ON COLUMN opportunity_snapshots.strategy_type IS 'Automatically classified strategy (signal_only/hybrid/true_arbitrage)';
COMMENT ON COLUMN opportunity_snapshots.price_differential IS 'Kalshi price - Polymarket price';
COMMENT ON COLUMN opportunity_snapshots.poly_volume_24h IS 'Polymarket 24h volume at detection time';
COMMENT ON COLUMN opportunity_snapshots.kalshi_volume_24h IS 'Kalshi 24h volume at detection time';
COMMENT ON COLUMN opportunity_snapshots.metadata IS 'Additional context (ticker, scores, etc.)';

COMMIT;
