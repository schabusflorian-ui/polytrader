-- Migration 026: Add Cross-Platform Market Data Tables
-- For tracking Kalshi, Manifold, and other prediction market platforms

BEGIN;

-- ============================================
-- CROSS-PLATFORM MARKETS (Market Matching)
-- ============================================
CREATE TABLE IF NOT EXISTS cross_platform_markets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    polymarket_market_id TEXT REFERENCES markets(id),
    platform TEXT NOT NULL CHECK (platform IN ('kalshi', 'manifold', 'predictit', 'futuur')),
    platform_market_id TEXT NOT NULL,
    platform_ticker TEXT,  -- For Kalshi tickers
    
    -- Matching info
    question_similarity FLOAT CHECK (question_similarity >= 0 AND question_similarity <= 1),
    match_method TEXT,  -- 'manual', 'keyword', 'entity', 'embedding'
    
    -- Timestamps
    first_matched_at TIMESTAMPTZ DEFAULT NOW(),
    last_synced_at TIMESTAMPTZ,
    
    CONSTRAINT unique_platform_market UNIQUE(platform, platform_market_id)
);

-- Indexes for cross-platform markets
CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_polymarket 
    ON cross_platform_markets(polymarket_market_id);

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_platform 
    ON cross_platform_markets(platform, platform_market_id);


-- ============================================
-- CROSS-PLATFORM PRICES (Time-Series Data)
-- ============================================
CREATE TABLE IF NOT EXISTS cross_platform_prices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cross_platform_market_id UUID REFERENCES cross_platform_markets(id),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Price data
    price NUMERIC CHECK (price >= 0 AND price <= 1),
    volume_24h NUMERIC,
    open_interest NUMERIC,
    liquidity NUMERIC,
    
    -- Arbitrage metrics
    price_differential NUMERIC,  -- vs Polymarket (positive = Kalshi higher)
    
    -- Metadata
    metadata JSONB
);

-- Create TimescaleDB hypertable
SELECT create_hypertable('cross_platform_prices', 'timestamp', if_not_exists => TRUE);

-- Indexes for cross-platform prices
CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_market_time 
    ON cross_platform_prices(cross_platform_market_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_timestamp 
    ON cross_platform_prices(timestamp DESC);


-- ============================================
-- ARBITRAGE OPPORTUNITIES (Materialized View)
-- ============================================
CREATE MATERIALIZED VIEW IF NOT EXISTS arbitrage_opportunities AS
SELECT
    cpm.id AS cross_platform_market_id,
    cpm.polymarket_market_id,
    cpm.platform,
    cpm.platform_ticker,
    cpp.timestamp,
    cpp.price AS platform_price,
    cpp.price_differential,
    ABS(cpp.price_differential) AS arbitrage_size,
    cpp.volume_24h,
    cpp.liquidity
FROM cross_platform_markets cpm
JOIN LATERAL (
    SELECT *
    FROM cross_platform_prices
    WHERE cross_platform_market_id = cpm.id
    ORDER BY timestamp DESC
    LIMIT 1
) cpp ON true
WHERE ABS(cpp.price_differential) >= 0.05  -- 5% threshold
    AND cpp.timestamp > NOW() - INTERVAL '1 hour'
ORDER BY ABS(cpp.price_differential) DESC;

-- Index for arbitrage opportunities
CREATE INDEX IF NOT EXISTS idx_arbitrage_opportunities_size 
    ON arbitrage_opportunities(arbitrage_size DESC);

COMMIT;
