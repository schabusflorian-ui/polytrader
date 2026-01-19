-- Migration 031: Enhance Cross-Platform Prices Table
-- Adds detailed price breakdown for both Polymarket and platform sides

BEGIN;

-- ============================================
-- ENHANCE CROSS-PLATFORM PRICES TABLE
-- ============================================

-- Rename existing columns to avoid conflicts
ALTER TABLE cross_platform_prices 
RENAME COLUMN price TO platform_price_legacy;

-- Add Polymarket price columns
ALTER TABLE cross_platform_prices
ADD COLUMN IF NOT EXISTS poly_bid NUMERIC(5, 4) CHECK (poly_bid >= 0 AND poly_bid <= 1),
ADD COLUMN IF NOT EXISTS poly_ask NUMERIC(5, 4) CHECK (poly_ask >= 0 AND poly_ask <= 1),
ADD COLUMN IF NOT EXISTS poly_mid NUMERIC(5, 4) CHECK (poly_mid >= 0 AND poly_mid <= 1),
ADD COLUMN IF NOT EXISTS poly_spread NUMERIC(5, 4) CHECK (poly_spread >= 0),
ADD COLUMN IF NOT EXISTS poly_volume_24h NUMERIC(20, 8) CHECK (poly_volume_24h >= 0);

-- Add Platform price columns
ALTER TABLE cross_platform_prices
ADD COLUMN IF NOT EXISTS platform_bid NUMERIC(5, 4) CHECK (platform_bid >= 0 AND platform_bid <= 1),
ADD COLUMN IF NOT EXISTS platform_ask NUMERIC(5, 4) CHECK (platform_ask >= 0 AND platform_ask <= 1),
ADD COLUMN IF NOT EXISTS platform_mid NUMERIC(5, 4) CHECK (platform_mid >= 0 AND platform_mid <= 1),
ADD COLUMN IF NOT EXISTS platform_spread NUMERIC(5, 4) CHECK (platform_spread >= 0),
ADD COLUMN IF NOT EXISTS platform_volume_24h NUMERIC(20, 8) CHECK (platform_volume_24h >= 0);

-- Add differential column
ALTER TABLE cross_platform_prices
ADD COLUMN IF NOT EXISTS spread_differential NUMERIC(5, 4);

-- Migrate legacy data if exists
UPDATE cross_platform_prices
SET platform_mid = platform_price_legacy
WHERE platform_mid IS NULL AND platform_price_legacy IS NOT NULL;

-- ============================================
-- ADD INDEXES FOR PERFORMANCE
-- ============================================

-- Index for finding large price differentials
CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_large_differential
    ON cross_platform_prices(ABS(price_differential))
    WHERE ABS(price_differential) > 0.03;

-- Index for recent prices with differentials
CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_recent_arb
    ON cross_platform_prices(cross_platform_market_id, timestamp DESC)
    WHERE ABS(price_differential) > 0.02;

-- Index for spread analysis
CREATE INDEX IF NOT EXISTS idx_cross_platform_prices_spread
    ON cross_platform_prices(timestamp DESC)
    WHERE poly_spread IS NOT NULL AND platform_spread IS NOT NULL;

-- ============================================
-- CREATE MATERIALIZED VIEW FOR LATEST PRICES
-- ============================================

DROP MATERIALIZED VIEW IF EXISTS latest_cross_platform_prices;

CREATE MATERIALIZED VIEW latest_cross_platform_prices AS
SELECT DISTINCT ON (cpm.id)
    cpm.id AS cross_platform_market_id,
    cpm.polymarket_market_id,
    cpm.platform,
    cpm.platform_ticker,
    cpp.timestamp,
    cpp.poly_bid,
    cpp.poly_ask,
    cpp.poly_mid,
    cpp.poly_spread,
    cpp.poly_volume_24h,
    cpp.platform_bid,
    cpp.platform_ask,
    cpp.platform_mid,
    cpp.platform_spread,
    cpp.platform_volume_24h,
    cpp.price_differential,
    cpp.spread_differential,
    ABS(cpp.price_differential) AS arbitrage_size
FROM cross_platform_markets cpm
JOIN cross_platform_prices cpp ON cpp.cross_platform_market_id = cpm.id
WHERE cpm.is_active = true
    AND cpm.verification_status = 'verified'
    AND cpp.timestamp > NOW() - INTERVAL '1 hour'
ORDER BY cpm.id, cpp.timestamp DESC;

-- Index for materialized view
CREATE INDEX IF NOT EXISTS idx_latest_cross_platform_prices_arb
    ON latest_cross_platform_prices(arbitrage_size DESC)
    WHERE arbitrage_size > 0.03;

CREATE INDEX IF NOT EXISTS idx_latest_cross_platform_prices_platform
    ON latest_cross_platform_prices(platform, arbitrage_size DESC);

-- ============================================
-- ADD COMMENTS FOR DOCUMENTATION
-- ============================================

COMMENT ON COLUMN cross_platform_prices.poly_bid IS 'Polymarket best bid price (0-1)';
COMMENT ON COLUMN cross_platform_prices.poly_ask IS 'Polymarket best ask price (0-1)';
COMMENT ON COLUMN cross_platform_prices.poly_mid IS 'Polymarket mid price (avg of bid/ask)';
COMMENT ON COLUMN cross_platform_prices.poly_spread IS 'Polymarket spread (ask - bid)';
COMMENT ON COLUMN cross_platform_prices.poly_volume_24h IS 'Polymarket 24h volume';

COMMENT ON COLUMN cross_platform_prices.platform_bid IS 'Platform best bid price (0-1)';
COMMENT ON COLUMN cross_platform_prices.platform_ask IS 'Platform best ask price (0-1)';
COMMENT ON COLUMN cross_platform_prices.platform_mid IS 'Platform mid price (avg of bid/ask)';
COMMENT ON COLUMN cross_platform_prices.platform_spread IS 'Platform spread (ask - bid)';
COMMENT ON COLUMN cross_platform_prices.platform_volume_24h IS 'Platform 24h volume';

COMMENT ON COLUMN cross_platform_prices.price_differential IS 'Price difference (platform_mid - poly_mid)';
COMMENT ON COLUMN cross_platform_prices.spread_differential IS 'Spread difference (platform_spread - poly_spread)';

COMMENT ON MATERIALIZED VIEW latest_cross_platform_prices IS 'Latest price snapshot for each active verified cross-platform market match';

COMMIT;
