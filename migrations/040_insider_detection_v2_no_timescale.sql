-- Migration 040: Enhanced Insider Detection System v2 (No TimescaleDB)
--
-- This is a modified version that removes TimescaleDB dependency for Railway
-- Original migration: 040_insider_detection_v2.sql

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

-- ============================================================================
-- 2. WALLET TRADES TABLE (for exact entry timing) - NO HYPERTABLE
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
    is_first_trade BOOLEAN DEFAULT FALSE,
    is_first_market_trade BOOLEAN DEFAULT FALSE,
    is_large_trade BOOLEAN DEFAULT FALSE,

    -- Context
    market_volume_24h DECIMAL(20, 8),
    market_liquidity DECIMAL(20, 8),
    position_pct_of_liquidity DECIMAL(5, 4),

    -- Source
    source VARCHAR(50) DEFAULT 'websocket',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for performance (instead of TimescaleDB hypertable)
CREATE INDEX IF NOT EXISTS idx_wallet_trades_trader_time
    ON wallet_trades(trader_address, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_trades_market_time
    ON wallet_trades(market_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_trades_timestamp
    ON wallet_trades(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wallet_trades_first_trade
    ON wallet_trades(is_first_trade, timestamp DESC)
    WHERE is_first_trade = TRUE;
CREATE INDEX IF NOT EXISTS idx_wallet_trades_large
    ON wallet_trades(is_large_trade, timestamp DESC)
    WHERE is_large_trade = TRUE;
CREATE INDEX IF NOT EXISTS idx_wallet_trades_fresh_large
    ON wallet_trades(trader_address, timestamp DESC)
    WHERE is_first_trade = TRUE AND is_large_trade = TRUE;

-- NOTE: TimescaleDB hypertable removed - using standard PostgreSQL indexes instead

-- ============================================================================
-- 3. FRESH WALLET ALERTS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_wallet_alerts (
    id SERIAL PRIMARY KEY,
    trader_address VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),

    -- Alert details
    alert_type VARCHAR(50) NOT NULL,
    trade_size_usd DECIMAL(20, 8) NOT NULL,
    trade_price DECIMAL(10, 6),
    wallet_age_hours DECIMAL(12, 2),

    -- Context
    market_question TEXT,
    market_category VARCHAR(100),
    market_volume_24h DECIMAL(20, 8),
    position_pct_of_liquidity DECIMAL(5, 4),

    -- Scoring
    suspicion_score DECIMAL(3, 2) NOT NULL,
    confidence DECIMAL(3, 2) NOT NULL,
    contributing_factors JSONB,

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

-- ============================================================================
-- 4. WALLET CLUSTERS TABLE (coordinated trading detection)
-- ============================================================================

CREATE TABLE IF NOT EXISTS wallet_clusters (
    id SERIAL PRIMARY KEY,
    cluster_id VARCHAR(100) NOT NULL UNIQUE,

    -- Cluster members
    member_addresses TEXT[] NOT NULL,
    member_count INT NOT NULL,
    primary_address VARCHAR(255),

    -- Cluster characteristics
    cluster_type VARCHAR(50),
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
    role VARCHAR(50),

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

-- ============================================================================
-- 6. VOLUME ANOMALIES TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS volume_anomalies (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),

    -- Anomaly details
    anomaly_type VARCHAR(50) NOT NULL,
    detected_at TIMESTAMPTZ NOT NULL,

    -- Volume metrics
    volume_1h DECIMAL(20, 8) NOT NULL,
    volume_24h_avg DECIMAL(20, 8),
    volume_7d_avg DECIMAL(20, 8),
    volume_multiplier DECIMAL(10, 2),

    -- Direction
    buy_volume DECIMAL(20, 8),
    sell_volume DECIMAL(20, 8),
    net_flow DECIMAL(20, 8),
    flow_imbalance DECIMAL(5, 4),

    -- Scoring
    anomaly_score DECIMAL(3, 2) NOT NULL,
    confidence DECIMAL(3, 2) NOT NULL,

    -- News correlation
    news_catalyst_detected BOOLEAN DEFAULT FALSE,
    news_source TEXT,
    hours_before_news DECIMAL(6, 2),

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

-- ============================================================================
-- 7. INSIDER TRADING SIGNALS TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS insider_trading_signals (
    id BIGSERIAL PRIMARY KEY,

    -- Signal source
    source_type VARCHAR(50) NOT NULL,
    source_id BIGINT,

    -- Market info
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    market_question TEXT,

    -- Signal details
    direction VARCHAR(10) NOT NULL,
    strength DECIMAL(3, 2) NOT NULL,
    confidence DECIMAL(3, 2) NOT NULL,
    expected_edge DECIMAL(5, 4),

    -- Contributing factors
    fresh_wallet_score DECIMAL(3, 2),
    cluster_score DECIMAL(3, 2),
    volume_anomaly_score DECIMAL(3, 2),
    timing_score DECIMAL(3, 2),
    category_accuracy_score DECIMAL(3, 2),

    -- Factor weights used
    factor_weights JSONB,

    -- Risk assessment
    false_positive_probability DECIMAL(3, 2),
    liquidity_risk DECIMAL(3, 2),

    -- Position sizing suggestion
    suggested_position_pct DECIMAL(5, 4),
    suggested_position_usd DECIMAL(20, 8),
    max_position_usd DECIMAL(20, 8),

    -- Entry/exit parameters
    entry_price_target DECIMAL(10, 6),
    take_profit_price DECIMAL(10, 6),
    stop_loss_price DECIMAL(10, 6),
    time_horizon_hours INT,

    -- Status
    status VARCHAR(20) DEFAULT 'active',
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

-- ============================================================================
-- 8. FUNCTIONS FOR REAL-TIME UPDATES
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
-- 9. UPDATE MIGRATION STATUS
-- ============================================================================

-- Mark migration as applied
UPDATE _migrations
SET status = 'applied', applied_at = NOW()
WHERE filename = '040_insider_detection_v2.sql';

-- Insert if not exists
INSERT INTO _migrations (filename, status, applied_at)
VALUES ('040_insider_detection_v2_no_timescale.sql', 'applied', NOW())
ON CONFLICT (filename) DO UPDATE SET status = 'applied', applied_at = NOW();
