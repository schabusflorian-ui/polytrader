-- Migration 032: Add Arbitrage Opportunities Table
-- Tracks detected arbitrage opportunities with full cost analysis

BEGIN;

-- ============================================
-- CREATE ARBITRAGE OPPORTUNITIES TABLE
-- ============================================

CREATE TABLE IF NOT EXISTS arbitrage_opportunities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    opportunity_id UUID NOT NULL UNIQUE,
    market_match_id TEXT NOT NULL,  -- References cross_platform_markets
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    
    -- Markets
    polymarket_market_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_market_id TEXT NOT NULL,
    platform_ticker TEXT,
    
    -- Prices
    polymarket_price NUMERIC(5, 4) NOT NULL CHECK (polymarket_price >= 0 AND polymarket_price <= 1),
    platform_price NUMERIC(5, 4) NOT NULL CHECK (platform_price >= 0 AND platform_price <= 1),
    price_differential NUMERIC(5, 4) NOT NULL,
    arbitrage_direction TEXT NOT NULL CHECK (arbitrage_direction IN ('buy_poly_sell_platform', 'buy_platform_sell_poly')),
    
    -- Profitability
    gross_profit_pct FLOAT NOT NULL,
    net_profit_pct FLOAT NOT NULL,
    roi_annualized FLOAT,
    
    -- Sizing
    min_profitable_size NUMERIC(20, 8) CHECK (min_profitable_size >= 0),
    max_recommended_size NUMERIC(20, 8) CHECK (max_recommended_size >= 0),
    optimal_size NUMERIC(20, 8) CHECK (optimal_size >= 0),
    
    -- Costs
    cost_breakdown JSONB NOT NULL,
    polymarket_fee NUMERIC(20, 8) NOT NULL,
    platform_fee NUMERIC(20, 8) NOT NULL,
    estimated_slippage_poly NUMERIC(20, 8) NOT NULL,
    estimated_slippage_platform NUMERIC(20, 8) NOT NULL,
    gas_cost_estimate NUMERIC(20, 8) NOT NULL,
    total_costs NUMERIC(20, 8) NOT NULL,
    
    -- Risk
    execution_risk TEXT NOT NULL CHECK (execution_risk IN ('low', 'medium', 'high')),
    resolution_risk TEXT NOT NULL CHECK (resolution_risk IN ('low', 'medium', 'high')),
    capital_lock_days INTEGER NOT NULL CHECK (capital_lock_days >= 0),
    liquidity_score FLOAT CHECK (liquidity_score >= 0 AND liquidity_score <= 1),
    
    -- Status
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'executed', 'cancelled')),
    confidence FLOAT NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Execution tracking
    executed_at TIMESTAMPTZ,
    execution_id UUID,
    realized_profit NUMERIC(20, 8),
    execution_notes TEXT,
    
    -- Metadata
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================
-- CREATE INDEXES
-- ============================================

-- Index for active opportunities sorted by profit
CREATE INDEX IF NOT EXISTS idx_arb_opps_active_profit
    ON arbitrage_opportunities(status, net_profit_pct DESC, detected_at DESC)
    WHERE status = 'active';

-- Index for finding opportunities by market
CREATE INDEX IF NOT EXISTS idx_arb_opps_market
    ON arbitrage_opportunities(market_match_id, detected_at DESC);

-- Index for finding opportunities by platform
CREATE INDEX IF NOT EXISTS idx_arb_opps_platform
    ON arbitrage_opportunities(platform, status, net_profit_pct DESC)
    WHERE status = 'active';

-- Index for high-confidence opportunities
CREATE INDEX IF NOT EXISTS idx_arb_opps_high_confidence
    ON arbitrage_opportunities(confidence DESC, net_profit_pct DESC)
    WHERE status = 'active' AND confidence > 0.7;

-- Index for expired opportunities cleanup
CREATE INDEX IF NOT EXISTS idx_arb_opps_expires
    ON arbitrage_opportunities(expires_at)
    WHERE status = 'active';

-- Index for polymarket market lookups
CREATE INDEX IF NOT EXISTS idx_arb_opps_poly_market
    ON arbitrage_opportunities(polymarket_market_id, detected_at DESC);

-- Index for execution tracking
CREATE INDEX IF NOT EXISTS idx_arb_opps_execution
    ON arbitrage_opportunities(execution_id)
    WHERE execution_id IS NOT NULL;

-- ============================================
-- CREATE UPDATED_AT TRIGGER
-- ============================================

CREATE OR REPLACE FUNCTION update_arbitrage_opportunities_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_update_arbitrage_opportunities_updated_at 
    ON arbitrage_opportunities;

CREATE TRIGGER trigger_update_arbitrage_opportunities_updated_at
    BEFORE UPDATE ON arbitrage_opportunities
    FOR EACH ROW
    EXECUTE FUNCTION update_arbitrage_opportunities_updated_at();

-- ============================================
-- CREATE AUTO-EXPIRATION FUNCTION
-- ============================================

CREATE OR REPLACE FUNCTION expire_old_arbitrage_opportunities()
RETURNS INTEGER AS $$
DECLARE
    expired_count INTEGER;
BEGIN
    UPDATE arbitrage_opportunities
    SET status = 'expired',
        updated_at = NOW()
    WHERE status = 'active'
        AND expires_at < NOW();
    
    GET DIAGNOSTICS expired_count = ROW_COUNT;
    RETURN expired_count;
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION expire_old_arbitrage_opportunities() IS 'Marks active opportunities as expired if past their expiration time';

-- ============================================
-- CREATE MATERIALIZED VIEW FOR ANALYTICS
-- ============================================

CREATE MATERIALIZED VIEW IF NOT EXISTS arbitrage_opportunity_stats AS
SELECT
    platform,
    DATE_TRUNC('day', detected_at) AS detection_date,
    COUNT(*) AS total_opportunities,
    COUNT(*) FILTER (WHERE status = 'executed') AS executed_count,
    AVG(net_profit_pct) AS avg_net_profit_pct,
    MAX(net_profit_pct) AS max_net_profit_pct,
    AVG(confidence) AS avg_confidence,
    AVG(liquidity_score) AS avg_liquidity_score,
    SUM(realized_profit) FILTER (WHERE status = 'executed') AS total_realized_profit,
    AVG(EXTRACT(EPOCH FROM (executed_at - detected_at))/60) FILTER (WHERE status = 'executed') AS avg_execution_time_minutes
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '90 days'
GROUP BY platform, DATE_TRUNC('day', detected_at)
ORDER BY detection_date DESC, platform;

-- Index for stats view
CREATE INDEX IF NOT EXISTS idx_arb_opp_stats_date
    ON arbitrage_opportunity_stats(detection_date DESC, platform);

-- ============================================
-- ADD COMMENTS FOR DOCUMENTATION
-- ============================================

COMMENT ON TABLE arbitrage_opportunities IS 'Detected cross-platform arbitrage opportunities with full cost and risk analysis';
COMMENT ON COLUMN arbitrage_opportunities.opportunity_id IS 'Unique identifier for this opportunity (for deduplication)';
COMMENT ON COLUMN arbitrage_opportunities.market_match_id IS 'Reference to cross_platform_markets match';
COMMENT ON COLUMN arbitrage_opportunities.price_differential IS 'Price difference (platform - polymarket)';
COMMENT ON COLUMN arbitrage_opportunities.arbitrage_direction IS 'Which side to buy/sell for profit';
COMMENT ON COLUMN arbitrage_opportunities.gross_profit_pct IS 'Profit before costs (0-1)';
COMMENT ON COLUMN arbitrage_opportunities.net_profit_pct IS 'Profit after all costs (0-1)';
COMMENT ON COLUMN arbitrage_opportunities.roi_annualized IS 'Annualized ROI accounting for capital lock time';
COMMENT ON COLUMN arbitrage_opportunities.cost_breakdown IS 'Detailed JSON breakdown of all costs';
COMMENT ON COLUMN arbitrage_opportunities.execution_risk IS 'Risk of execution failure (low/medium/high)';
COMMENT ON COLUMN arbitrage_opportunities.resolution_risk IS 'Risk of different market resolutions (low/medium/high)';
COMMENT ON COLUMN arbitrage_opportunities.liquidity_score IS 'Liquidity quality score (0-1)';
COMMENT ON COLUMN arbitrage_opportunities.confidence IS 'Overall confidence in opportunity (0-1)';
COMMENT ON COLUMN arbitrage_opportunities.status IS 'Current status: active, expired, executed, or cancelled';

COMMIT;
