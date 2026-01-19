-- Migration 026: Add Cross-Platform Tables (SQLite Compatible)
-- For tracking Kalshi, Manifold, and other prediction market platforms

BEGIN TRANSACTION;

-- ============================================
-- CROSS-PLATFORM MARKETS
-- ============================================
CREATE TABLE IF NOT EXISTS cross_platform_markets (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    polymarket_market_id TEXT REFERENCES markets(id),
    platform TEXT NOT NULL CHECK (platform IN ('kalshi', 'manifold', 'predictit', 'futuur')),
    platform_market_id TEXT NOT NULL,
    platform_ticker TEXT,
    
    -- Matching info
    question_similarity REAL CHECK (question_similarity >= 0 AND question_similarity <= 1),
    match_method TEXT,
    
    -- Timestamps
    first_matched_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_synced_at TIMESTAMP,
    
    UNIQUE(platform, platform_market_id)
);

-- Indexes for cross-platform markets
CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_polymarket 
    ON cross_platform_markets(polymarket_market_id);

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_platform 
    ON cross_platform_markets(platform, platform_market_id);

-- ============================================
-- CROSS-PLATFORM PRICES
-- ============================================
CREATE TABLE IF NOT EXISTS cross_platform_prices (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    cross_platform_market_id TEXT REFERENCES cross_platform_markets(id),
    timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- Price data
    price REAL CHECK (price >= 0 AND price <= 1),
    volume_24h REAL,
    open_interest REAL,
    liquidity REAL,
    
    -- Arbitrage metrics
    price_differential REAL,
    
    -- Metadata
    metadata TEXT  -- JSON
);

-- Indexes for cross-platform prices
CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_market_time 
    ON cross_platform_prices(cross_platform_market_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_timestamp 
    ON cross_platform_prices(timestamp DESC);

-- ============================================
-- ARBITRAGE OPPORTUNITIES VIEW
-- ============================================
CREATE VIEW IF NOT EXISTS arbitrage_opportunities AS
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
JOIN (
    SELECT 
        cross_platform_market_id,
        price,
        price_differential,
        volume_24h,
        liquidity,
        timestamp,
        ROW_NUMBER() OVER (PARTITION BY cross_platform_market_id ORDER BY timestamp DESC) as rn
    FROM cross_platform_prices
    WHERE timestamp > DATETIME('now', '-1 hour')
) cpp ON cpp.cross_platform_market_id = cpm.id AND cpp.rn = 1
WHERE ABS(cpp.price_differential) >= 0.05
ORDER BY ABS(cpp.price_differential) DESC;

COMMIT;
