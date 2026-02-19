-- Migration 040: Enhanced Insider Detection System v2
-- 
-- This migration adds comprehensive tables for:
-- 1. Wallet trades tracking (exact timestamps for entry timing analysis)
-- 2. Fresh wallet detection (new wallets making large bets)
-- 3. Wallet clustering (coordinated trading detection)
-- 4. Volume anomaly detection (unusual market activity)
-- 5. Enhanced trader_profiles with wallet age tracking

-- ============================================================================
-- 1. ALTER TRADER_PROFILES FOR WALLET AGE TRACKING
-- ============================================================================

-- Add columns for fresh wallet detection
ALTER TABLE trader_profiles 
ADD COLUMN IF NOT EXISTS first_seen_timestamp TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS wallet_age_hours DECIMAL(12, 2),
ADD COLUMN IF NOT EXISTS is_fresh_wallet BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS funding_source_address VARCHAR(255),
ADD COLUMN IF NOT EXISTS trade_count_7d INT DEFAULT 0,
ADD COLUMN IF NOT EXISTS largest_single_trade DECIMAL(20, 8),
ADD COLUMN IF NOT EXISTS is_suspected_bot BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS is_suspected_arbitrageur BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS is_market_maker BOOLEAN DEFAULT FALSE;

-- Index for fresh wallet queries
CREATE INDEX IF NOT EXISTS idx_trader_profiles_fresh_wallet 
    ON trader_profiles(is_fresh_wallet, first_seen_timestamp DESC) 
    WHERE is_fresh_wallet = TRUE;

CREATE INDEX IF NOT EXISTS idx_trader_profiles_wallet_age 
    ON trader_profiles(wallet_age_hours) 
    WHERE wallet_age_hours IS NOT NULL;

COMMENT ON COLUMN trader_profiles.first_seen_timestamp IS 'First time this wallet was seen on Polymarket';
COMMENT ON COLUMN trader_profiles.wallet_age_hours IS 'Hours since first activity on Polymarket';
COMMENT ON COLUMN trader_profiles.is_fresh_wallet IS 'TRUE if wallet age < 7 days';
COMMENT ON COLUMN trader_profiles.funding_source_address IS 'Address that funded this wallet (for cluster detection)';

-- ============================================================================
-- 2. WALLET TRADES TABLE (for exact entry timing)
-- ============================================================================

CREATE TABLE IF NOT EXISTS wallet_trades (
    id BIGSERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    
    -- Trade details
    side VARCHAR(10) NOT NULL,  -- 'buy' or 'sell'
    size_usd DECIMAL(20, 6) NOT NULL,
    quantity DECIMAL(20, 8),
    price DECIMAL(10, 6) NOT NULL,
    
    -- Timing
    timestamp TIMESTAMPTZ NOT NULL,
    
    -- Flags
    is_first_trade BOOLEAN DEFAULT FALSE,  -- First trade ever for this wallet
    is_first_market_trade BOOLEAN DEFAULT FALSE,  -- First trade in this market
    is_large_trade BOOLEAN DEFAULT FALSE,  -- > $5k threshold
    
    -- Context
    market_volume_24h DECIMAL(20, 8),  -- Market volume at time of trade
    market_liquidity DECIMAL(20, 8),  -- Market liquidity at time of trade
    position_pct_of_liquidity DECIMAL(5, 4),  -- size / liquidity
    
    -- Source
    source VARCHAR(50) DEFAULT 'websocket',  -- 'websocket', 'api', 'backfill'
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_wallet_trades_trader_time 
    ON wallet_trades(trader_address, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_trades_market_time 
    ON wallet_trades(market_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_trades_first_trade 
    ON wallet_trades(is_first_trade, timestamp DESC) 
    WHERE is_first_trade = TRUE;
CREATE INDEX IF NOT EXISTS idx_wallet_trades_large 
    ON wallet_trades(is_large_trade, timestamp DESC) 
    WHERE is_large_trade = TRUE;
CREATE INDEX IF NOT EXISTS idx_wallet_trades_fresh_large 
    ON wallet_trades(trader_address, timestamp DESC) 
    WHERE is_first_trade = TRUE AND is_large_trade = TRUE;

-- Convert to TimescaleDB hypertable for efficient time-series queries
SELECT create_hypertable('wallet_trades', 'timestamp', 
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE);

COMMENT ON TABLE wallet_trades IS 'Individual trades by wallet for entry timing and pattern analysis';
COMMENT ON COLUMN wallet_trades.is_first_trade IS 'TRUE if this is the first trade ever for this wallet';
COMMENT ON COLUMN wallet_trades.is_large_trade IS 'TRUE if trade size > $5,000';

-- ============================================================================
-- 3. FRESH WALLET ALERTS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_wallet_alerts (
    id SERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    
    -- Alert details
    alert_type VARCHAR(50) NOT NULL,  -- 'fresh_large_bet', 'niche_market_entry', 'high_conviction'
    trade_size_usd DECIMAL(20, 8) NOT NULL,
    trade_price DECIMAL(10, 6),
    wallet_age_hours DECIMAL(12, 2),  -- Age at time of trade
    
    -- Context
    market_question TEXT,
    market_category VARCHAR(100),
    market_volume_24h DECIMAL(20, 8),
    position_pct_of_liquidity DECIMAL(5, 4),
    
    -- Scoring
    suspicion_score DECIMAL(3, 2) NOT NULL,  -- 0-1
    confidence DECIMAL(3, 2) NOT NULL,
    contributing_factors JSONB,  -- Array of factors that contributed to score
    
    -- Outcome tracking
    trade_timestamp TIMESTAMPTZ NOT NULL,
    market_resolution_date TIMESTAMPTZ,
    resolved BOOLEAN DEFAULT FALSE,
    was_profitable BOOLEAN,
    pnl_usd DECIMAL(20, 8),
    
    -- Processing status
    processed BOOLEAN DEFAULT FALSE,
    signal_generated BOOLEAN DEFAULT FALSE,
    signal_id BIGINT,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_fresh_wallet_alerts_score 
    ON fresh_wallet_alerts(suspicion_score DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fresh_wallet_alerts_unprocessed 
    ON fresh_wallet_alerts(processed) WHERE processed = FALSE;
CREATE INDEX IF NOT EXISTS idx_fresh_wallet_alerts_trader 
    ON fresh_wallet_alerts(trader_address, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fresh_wallet_alerts_market 
    ON fresh_wallet_alerts(market_id, created_at DESC);

COMMENT ON TABLE fresh_wallet_alerts IS 'Alerts for suspicious fresh wallet activity';
COMMENT ON COLUMN fresh_wallet_alerts.suspicion_score IS 'Overall suspicion score (0-1), higher = more suspicious';

-- ============================================================================
-- 4. WALLET CLUSTERS TABLE (coordinated trading detection)
-- ============================================================================

CREATE TABLE IF NOT EXISTS wallet_clusters (
    id SERIAL PRIMARY KEY,
    cluster_id VARCHAR(100) NOT NULL UNIQUE,
    
    -- Cluster members
    member_addresses TEXT[] NOT NULL,
    member_count INT NOT NULL,
    primary_address VARCHAR(255),  -- Suspected main wallet
    
    -- Cluster characteristics
    cluster_type VARCHAR(50),  -- 'funding_linked', 'timing_synchronized', 'behavior_similar', 'mixed'
    confidence DECIMAL(3, 2) NOT NULL,
    
    -- Detection signals
    shared_funding_source BOOLEAN DEFAULT FALSE,
    funding_source_address VARCHAR(255),
    synchronized_trades_count INT DEFAULT 0,
    similar_position_sizes BOOLEAN DEFAULT FALSE,
    similar_market_selection BOOLEAN DEFAULT FALSE,
    
    -- Aggregate metrics
    total_volume_usd DECIMAL(20, 8),
    total_pnl_usd DECIMAL(20, 8),
    combined_win_rate DECIMAL(5, 4),
    avg_member_age_hours DECIMAL(12, 2),
    
    -- Flags
    flagged_for_review BOOLEAN DEFAULT FALSE,
    is_insider_cluster BOOLEAN DEFAULT FALSE,
    insider_score DECIMAL(3, 2),
    
    -- Timestamps
    first_detected TIMESTAMPTZ DEFAULT NOW(),
    last_activity TIMESTAMPTZ,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_wallet_clusters_confidence 
    ON wallet_clusters(confidence DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_clusters_insider 
    ON wallet_clusters(is_insider_cluster, insider_score DESC) 
    WHERE is_insider_cluster = TRUE;
CREATE INDEX IF NOT EXISTS idx_wallet_clusters_type 
    ON wallet_clusters(cluster_type);

COMMENT ON TABLE wallet_clusters IS 'Groups of wallets showing coordinated trading behavior';
COMMENT ON COLUMN wallet_clusters.cluster_type IS 'Type of cluster: funding_linked, timing_synchronized, behavior_similar, mixed';

-- ============================================================================
-- 5. CLUSTER MEMBERSHIPS TABLE (many-to-many)
-- ============================================================================

CREATE TABLE IF NOT EXISTS cluster_memberships (
    id SERIAL PRIMARY KEY,
    cluster_id VARCHAR(100) NOT NULL REFERENCES wallet_clusters(cluster_id) ON DELETE CASCADE,
    trader_address VARCHAR(255) NOT NULL,
    
    -- Membership details
    membership_confidence DECIMAL(3, 2) NOT NULL,
    is_primary_member BOOLEAN DEFAULT FALSE,
    
    -- Role in cluster
    role VARCHAR(50),  -- 'leader', 'follower', 'funder', 'unknown'
    
    -- Activity stats
    trades_within_cluster INT DEFAULT 0,
    volume_within_cluster DECIMAL(20, 8),
    
    added_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(cluster_id, trader_address)
);

CREATE INDEX IF NOT EXISTS idx_cluster_memberships_trader 
    ON cluster_memberships(trader_address);
CREATE INDEX IF NOT EXISTS idx_cluster_memberships_cluster 
    ON cluster_memberships(cluster_id);

COMMENT ON TABLE cluster_memberships IS 'Membership of wallets in trading clusters';

-- ============================================================================
-- 6. VOLUME ANOMALIES TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS volume_anomalies (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    
    -- Anomaly details
    anomaly_type VARCHAR(50) NOT NULL,  -- 'volume_spike', 'directional_imbalance', 'unusual_timing', 'whale_activity'
    detected_at TIMESTAMPTZ NOT NULL,
    
    -- Volume metrics
    volume_1h DECIMAL(20, 8) NOT NULL,
    volume_24h_avg DECIMAL(20, 8),
    volume_7d_avg DECIMAL(20, 8),
    volume_multiplier DECIMAL(10, 2),  -- volume_1h / volume_24h_avg
    
    -- Direction
    buy_volume DECIMAL(20, 8),
    sell_volume DECIMAL(20, 8),
    net_flow DECIMAL(20, 8),
    flow_imbalance DECIMAL(5, 4),  -- -1 to 1
    
    -- Scoring
    anomaly_score DECIMAL(3, 2) NOT NULL,  -- 0-1
    confidence DECIMAL(3, 2) NOT NULL,
    
    -- News correlation
    news_catalyst_detected BOOLEAN DEFAULT FALSE,
    news_source TEXT,
    hours_before_news DECIMAL(6, 2),  -- Negative if after news
    
    -- Wallets involved
    contributing_wallets TEXT[],
    fresh_wallet_count INT DEFAULT 0,
    whale_count INT DEFAULT 0,
    
    -- Outcome tracking
    price_at_detection DECIMAL(10, 6),
    price_1h_later DECIMAL(10, 6),
    price_24h_later DECIMAL(10, 6),
    price_change_1h DECIMAL(10, 6),
    price_change_24h DECIMAL(10, 6),
    
    -- Processing
    processed BOOLEAN DEFAULT FALSE,
    signal_generated BOOLEAN DEFAULT FALSE,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_volume_anomalies_market_time 
    ON volume_anomalies(market_id, detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_volume_anomalies_score 
    ON volume_anomalies(anomaly_score DESC, detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_volume_anomalies_unprocessed 
    ON volume_anomalies(processed) WHERE processed = FALSE;
CREATE INDEX IF NOT EXISTS idx_volume_anomalies_type 
    ON volume_anomalies(anomaly_type, detected_at DESC);

COMMENT ON TABLE volume_anomalies IS 'Detected volume anomalies and unusual market activity';
COMMENT ON COLUMN volume_anomalies.volume_multiplier IS 'Ratio of current volume to 24h average (>5 = significant spike)';

-- ============================================================================
-- 7. INSIDER TRADING SIGNALS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS insider_trading_signals (
    id BIGSERIAL PRIMARY KEY,
    
    -- Signal source
    source_type VARCHAR(50) NOT NULL,  -- 'fresh_wallet', 'cluster', 'volume_anomaly', 'timing_pattern', 'combined'
    source_id BIGINT,  -- Reference to source table
    
    -- Market info
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    market_question TEXT,
    
    -- Signal details
    direction VARCHAR(10) NOT NULL,  -- 'BUY' or 'SELL'
    strength DECIMAL(3, 2) NOT NULL,  -- 0-1
    confidence DECIMAL(3, 2) NOT NULL,  -- 0-1
    expected_edge DECIMAL(5, 4),  -- Expected return
    
    -- Contributing factors (weights must sum to 1)
    fresh_wallet_score DECIMAL(3, 2),
    cluster_score DECIMAL(3, 2),
    volume_anomaly_score DECIMAL(3, 2),
    timing_score DECIMAL(3, 2),
    category_accuracy_score DECIMAL(3, 2),
    
    -- Factor weights used
    factor_weights JSONB,
    
    -- Risk assessment
    false_positive_probability DECIMAL(3, 2),  -- Estimated FP rate
    liquidity_risk DECIMAL(3, 2),  -- Can we execute without moving price
    
    -- Position sizing suggestion
    suggested_position_pct DECIMAL(5, 4),  -- % of portfolio
    suggested_position_usd DECIMAL(20, 8),
    max_position_usd DECIMAL(20, 8),
    
    -- Entry/exit parameters
    entry_price_target DECIMAL(10, 6),
    take_profit_price DECIMAL(10, 6),
    stop_loss_price DECIMAL(10, 6),
    time_horizon_hours INT,  -- Expected holding period
    
    -- Status
    status VARCHAR(20) DEFAULT 'active',  -- 'active', 'executed', 'expired', 'cancelled'
    generated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    
    -- Execution tracking
    executed BOOLEAN DEFAULT FALSE,
    execution_timestamp TIMESTAMPTZ,
    execution_price DECIMAL(10, 6),
    execution_size DECIMAL(20, 8),
    
    -- Outcome tracking
    closed BOOLEAN DEFAULT FALSE,
    closed_at TIMESTAMPTZ,
    close_price DECIMAL(10, 6),
    realized_pnl DECIMAL(20, 8),
    actual_edge DECIMAL(5, 4),
    was_profitable BOOLEAN,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_insider_signals_active 
    ON insider_trading_signals(status, strength DESC, generated_at DESC) 
    WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_insider_signals_market 
    ON insider_trading_signals(market_id, generated_at DESC);
CREATE INDEX IF NOT EXISTS idx_insider_signals_source 
    ON insider_trading_signals(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_insider_signals_outcome 
    ON insider_trading_signals(was_profitable, closed_at DESC) 
    WHERE closed = TRUE;

COMMENT ON TABLE insider_trading_signals IS 'Trading signals generated from insider detection patterns';
COMMENT ON COLUMN insider_trading_signals.expected_edge IS 'Expected return after accounting for probability of false positive';

-- ============================================================================
-- 8. VIEWS FOR ANALYSIS
-- ============================================================================

-- Fresh wallet activity view
CREATE OR REPLACE VIEW fresh_wallet_activity AS
SELECT 
    wt.trader_address,
    tp.wallet_age_hours,
    tp.first_seen_timestamp,
    COUNT(*) as trade_count,
    SUM(wt.size_usd) as total_volume,
    MAX(wt.size_usd) as largest_trade,
    COUNT(DISTINCT wt.market_id) as markets_traded,
    MAX(wt.timestamp) as last_trade,
    BOOL_OR(wt.is_large_trade) as has_large_trades
FROM wallet_trades wt
JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
WHERE tp.is_fresh_wallet = TRUE
  AND wt.timestamp > NOW() - INTERVAL '7 days'
GROUP BY wt.trader_address, tp.wallet_age_hours, tp.first_seen_timestamp
ORDER BY total_volume DESC;

COMMENT ON VIEW fresh_wallet_activity IS 'Recent activity from fresh wallets (< 7 days old)';

-- High suspicion alerts view
CREATE OR REPLACE VIEW high_suspicion_alerts AS
SELECT 
    fwa.*,
    tp.win_rate as wallet_win_rate,
    tp.total_pnl as wallet_pnl,
    tp.total_trades as wallet_total_trades
FROM fresh_wallet_alerts fwa
JOIN trader_profiles tp ON fwa.trader_address = tp.trader_id
WHERE fwa.suspicion_score > 0.7
  AND fwa.processed = FALSE
ORDER BY fwa.suspicion_score DESC, fwa.created_at DESC;

COMMENT ON VIEW high_suspicion_alerts IS 'High suspicion fresh wallet alerts pending processing';

-- Active insider signals view
CREATE OR REPLACE VIEW active_insider_signals AS
SELECT 
    its.*,
    m.question as market_question_full,
    m.end_date as market_end_date,
    o.name as outcome_name,
    o.price as current_price
FROM insider_trading_signals its
JOIN markets m ON its.market_id = m.id
LEFT JOIN outcomes o ON its.outcome_id = o.id
WHERE its.status = 'active'
  AND (its.expires_at IS NULL OR its.expires_at > NOW())
ORDER BY its.strength DESC, its.confidence DESC;

COMMENT ON VIEW active_insider_signals IS 'Active insider trading signals ready for execution';

-- Cluster activity view
CREATE OR REPLACE VIEW cluster_activity AS
SELECT 
    wc.cluster_id,
    wc.cluster_type,
    wc.member_count,
    wc.total_volume_usd,
    wc.combined_win_rate,
    wc.insider_score,
    wc.confidence,
    COUNT(wt.id) as recent_trades,
    SUM(wt.size_usd) as recent_volume
FROM wallet_clusters wc
LEFT JOIN cluster_memberships cm ON wc.cluster_id = cm.cluster_id
LEFT JOIN wallet_trades wt ON cm.trader_address = wt.trader_address 
    AND wt.timestamp > NOW() - INTERVAL '24 hours'
WHERE wc.is_insider_cluster = TRUE OR wc.confidence > 0.7
GROUP BY wc.cluster_id, wc.cluster_type, wc.member_count, 
         wc.total_volume_usd, wc.combined_win_rate, wc.insider_score, wc.confidence
ORDER BY wc.insider_score DESC NULLS LAST, recent_volume DESC;

COMMENT ON VIEW cluster_activity IS 'Active insider clusters with recent trading activity';

-- ============================================================================
-- 9. FUNCTIONS FOR REAL-TIME UPDATES
-- ============================================================================

-- Function to update wallet age
CREATE OR REPLACE FUNCTION update_wallet_age()
RETURNS TRIGGER AS $$
BEGIN
    -- Calculate wallet age in hours
    NEW.wallet_age_hours := EXTRACT(EPOCH FROM (NOW() - NEW.first_seen_timestamp)) / 3600;
    
    -- Mark as fresh wallet if < 168 hours (7 days)
    NEW.is_fresh_wallet := NEW.wallet_age_hours < 168;
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger to update wallet age on profile updates
DROP TRIGGER IF EXISTS trigger_update_wallet_age ON trader_profiles;
CREATE TRIGGER trigger_update_wallet_age
    BEFORE INSERT OR UPDATE OF first_seen_timestamp ON trader_profiles
    FOR EACH ROW
    WHEN (NEW.first_seen_timestamp IS NOT NULL)
    EXECUTE FUNCTION update_wallet_age();

-- Function to detect large trades
CREATE OR REPLACE FUNCTION check_large_trade()
RETURNS TRIGGER AS $$
BEGIN
    -- Mark as large trade if > $5000
    NEW.is_large_trade := NEW.size_usd > 5000;
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger to mark large trades
DROP TRIGGER IF EXISTS trigger_check_large_trade ON wallet_trades;
CREATE TRIGGER trigger_check_large_trade
    BEFORE INSERT ON wallet_trades
    FOR EACH ROW
    EXECUTE FUNCTION check_large_trade();

-- ============================================================================
-- 10. GRANT PERMISSIONS
-- ============================================================================

-- Grant permissions to polytrader user (if exists)
-- Note: Views are included in ALL TABLES grant, no separate VIEWS grant needed
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'polytrader') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO polytrader;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO polytrader;
    END IF;
END $$;

-- ============================================================================
-- MIGRATION COMPLETE
-- ============================================================================

-- Record migration
INSERT INTO schema_migrations (version, applied_at) 
VALUES (40, NOW())
ON CONFLICT (version) DO NOTHING;
