-- Migration 017: Add Trader Profiling and Quality Analysis Tables
-- Purpose: Enable comprehensive factor analysis with trader behavior, market quality, flow tracking, and correlations
-- Multi-Purpose Design: Supports factor analysis, whale tracking, statistics, risk monitoring, and strategy research

-- ============================================
-- 1. TRADER PROFILES TABLE
-- ============================================
-- Multi-Purpose: Factor Analysis + Whale Tracking + Statistics + Copytrading
CREATE TABLE IF NOT EXISTS trader_profiles (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) UNIQUE NOT NULL,  -- Anonymous hash of wallet address
    
    -- Basic Trading Metrics (for statistics/reporting)
    total_trades INT DEFAULT 0,
    profitable_trades INT DEFAULT 0,
    losing_trades INT DEFAULT 0,
    win_rate DECIMAL(5,4),  -- profitable_trades / total_trades
    
    -- P&L Metrics (for performance tracking)
    total_pnl DECIMAL(20,8) DEFAULT 0,
    realized_pnl DECIMAL(20,8) DEFAULT 0,
    unrealized_pnl DECIMAL(20,8) DEFAULT 0,
    max_profit DECIMAL(20,8),  -- Largest single winning trade
    max_loss DECIMAL(20,8),    -- Largest single losing trade
    
    -- Position Sizing (for whale identification)
    avg_position_size DECIMAL(20,8),
    max_position_size DECIMAL(20,8),
    total_volume_traded DECIMAL(20,8),  -- Cumulative volume across all trades
    
    -- Behavioral Metrics (for strategy profiling)
    avg_hold_duration_hours DECIMAL(10,2),
    median_hold_duration_hours DECIMAL(10,2),
    trade_frequency_per_day DECIMAL(10,2),
    preferred_categories TEXT[],  -- Array of most-traded categories
    
    -- Classification (for filtering/segmentation)
    trader_tier VARCHAR(20),  -- 'whale', 'profitable', 'average', 'novice'
    risk_profile VARCHAR(20),  -- 'conservative', 'moderate', 'aggressive'
    trading_style VARCHAR(20), -- 'scalper', 'day_trader', 'swing_trader', 'investor'
    
    -- Timestamps (for time-series analysis)
    first_trade_date TIMESTAMP,
    last_trade_date TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT check_win_rate CHECK (win_rate >= 0 AND win_rate <= 1)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_trader_profiles_tier ON trader_profiles(trader_tier);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_volume ON trader_profiles(total_volume_traded DESC);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_pnl ON trader_profiles(total_pnl DESC);
CREATE INDEX IF NOT EXISTS idx_trader_profiles_last_trade ON trader_profiles(last_trade_date DESC);

-- ============================================
-- 2. MARKET SUCCESS METRICS TABLE
-- ============================================
-- Multi-Purpose: Quality Analysis + Market Research + Strategy Selection
CREATE TABLE IF NOT EXISTS market_success_metrics (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    
    -- Trader Participation (for market popularity analysis)
    total_traders INT DEFAULT 0,
    unique_traders INT DEFAULT 0,
    whale_traders INT DEFAULT 0,
    profitable_traders INT DEFAULT 0,
    losing_traders INT DEFAULT 0,
    
    -- P&L Distribution (for market attractiveness)
    avg_trader_pnl DECIMAL(20,8),
    median_trader_pnl DECIMAL(20,8),
    stddev_trader_pnl DECIMAL(20,8),  -- Variance in outcomes
    max_trader_profit DECIMAL(20,8),
    max_trader_loss DECIMAL(20,8),
    
    -- Volume Analysis (for whale tracking)
    total_volume DECIMAL(20,8),
    whale_volume DECIMAL(20,8),
    whale_volume_pct DECIMAL(5,2),  -- % of volume from whales
    retail_volume_pct DECIMAL(5,2),  -- % from non-whales
    
    -- Market Quality Indicators (for risk assessment)
    resolution_date TIMESTAMP,
    resolution_quality_score DECIMAL(3,2),  -- 0-1 scale (0=disputed, 1=clean)
    was_disputed BOOLEAN DEFAULT FALSE,
    dispute_duration_hours INT,  -- Time to resolve disputes
    manipulation_score DECIMAL(3,2),  -- 0-1 risk score (ML model output)
    price_manipulation_events INT DEFAULT 0,  -- Detected manipulation attempts
    
    -- Trading Difficulty (for strategy selection)
    sharpe_ratio DECIMAL(10,4),  -- Risk-adjusted returns
    profit_factor DECIMAL(10,4),  -- Gross profit / gross loss
    win_rate_all_traders DECIMAL(5,4),  -- What % of traders made money
    
    -- Metadata
    calculation_date TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT check_quality_score CHECK (resolution_quality_score >= 0 AND resolution_quality_score <= 1),
    CONSTRAINT check_manipulation_score CHECK (manipulation_score >= 0 AND manipulation_score <= 1)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_market_success_market_id ON market_success_metrics(market_id);
CREATE INDEX IF NOT EXISTS idx_market_success_quality ON market_success_metrics(resolution_quality_score DESC);
CREATE INDEX IF NOT EXISTS idx_market_success_whale_pct ON market_success_metrics(whale_volume_pct DESC);
CREATE INDEX IF NOT EXISTS idx_market_success_sharpe ON market_success_metrics(sharpe_ratio DESC);

-- ============================================
-- 3. MARKET FLOW METRICS TABLE
-- ============================================
-- Multi-Purpose: Flow Analysis + Real-Time Signals + Whale Tracking
CREATE TABLE IF NOT EXISTS market_flow_metrics (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,  -- 5-minute intervals for real-time tracking
    
    -- Order Flow (for momentum/reversal signals)
    buy_volume DECIMAL(20,8),
    sell_volume DECIMAL(20,8),
    total_volume DECIMAL(20,8),  -- buy + sell
    net_flow DECIMAL(20,8),  -- buy_volume - sell_volume
    flow_imbalance DECIMAL(5,4),  -- net_flow / total_volume (-1 to 1)
    
    -- Trade Size Distribution (for whale activity detection)
    small_trade_count INT,   -- < 25th percentile
    medium_trade_count INT,  -- 25th-75th percentile
    large_trade_count INT,   -- 75th-90th percentile
    whale_trade_count INT,   -- > 90th percentile
    
    -- Whale Flow Analysis (for smart money tracking)
    whale_buy_volume DECIMAL(20,8),
    whale_sell_volume DECIMAL(20,8),
    whale_net_flow DECIMAL(20,8),
    whale_imbalance DECIMAL(5,4),  -- Separate imbalance for whales only
    
    -- Order Book Microstructure (for liquidity analysis)
    orderbook_imbalance DECIMAL(5,4),  -- (bid_depth - ask_depth) / total_depth
    bid_depth DECIMAL(20,8),
    ask_depth DECIMAL(20,8),
    spread_bps INT,  -- Spread in basis points (10000 = 100%)
    effective_spread_bps INT,  -- Volume-weighted actual spread paid
    
    -- Price Impact (for liquidity measurement)
    price_impact_1k DECIMAL(10,6),  -- % price move for $1k trade
    price_impact_10k DECIMAL(10,6),  -- % price move for $10k trade
    
    -- Metadata
    interval_minutes INT DEFAULT 5,  -- Aggregation window
    created_at TIMESTAMP DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT check_flow_imbalance CHECK (flow_imbalance >= -1 AND flow_imbalance <= 1)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_flow_market_time ON market_flow_metrics(market_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_flow_outcome_time ON market_flow_metrics(outcome_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_flow_whale_imbalance ON market_flow_metrics(whale_imbalance) WHERE whale_imbalance IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_flow_timestamp ON market_flow_metrics(timestamp DESC);

-- ============================================
-- 4. CROSS-MARKET CORRELATIONS TABLE
-- ============================================
-- Multi-Purpose: Diversification + Pair Trading + Risk Management
CREATE TABLE IF NOT EXISTS cross_market_correlations (
    id SERIAL PRIMARY KEY,
    market_id_1 VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    market_id_2 VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    
    -- Rolling Correlation Windows (for different time horizons)
    correlation_1d DECIMAL(5,4),   -- Daily correlation (volatile, for scalping)
    correlation_7d DECIMAL(5,4),   -- Weekly (for short-term strategies)
    correlation_30d DECIMAL(5,4),  -- Monthly (for portfolio construction)
    correlation_90d DECIMAL(5,4),  -- Quarterly (for long-term diversification)
    
    -- Statistical Significance
    p_value DECIMAL(6,4),  -- Statistical significance of correlation
    observations_count INT,  -- Number of data points used
    
    -- Clustering (for basket strategies)
    cluster_id INT,  -- Markets that move together
    cluster_strength DECIMAL(5,4),  -- How strongly correlated to cluster center
    
    -- Causality (for lead-lag strategies)
    granger_causality_1_to_2 DECIMAL(5,4),  -- Does market 1 predict market 2?
    granger_causality_2_to_1 DECIMAL(5,4),  -- Does market 2 predict market 1?
    lead_lag_hours DECIMAL(6,2),  -- Time lag between markets (+ means 1 leads 2)
    
    -- Relationship Type (for strategy selection)
    relationship_type VARCHAR(20),  -- 'positive', 'negative', 'none', 'non_linear'
    relationship_strength VARCHAR(20),  -- 'strong', 'moderate', 'weak'
    
    -- Metadata
    calculation_date TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Constraints
    UNIQUE(market_id_1, market_id_2)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_correlations_market1 ON cross_market_correlations(market_id_1);
CREATE INDEX IF NOT EXISTS idx_correlations_market2 ON cross_market_correlations(market_id_2);
CREATE INDEX IF NOT EXISTS idx_correlations_cluster ON cross_market_correlations(cluster_id);
CREATE INDEX IF NOT EXISTS idx_correlations_30d ON cross_market_correlations(correlation_30d) WHERE correlation_30d IS NOT NULL;

-- ============================================
-- 5. TRADER MARKET ACTIVITY TABLE
-- ============================================
-- Track which traders are active in which markets
CREATE TABLE IF NOT EXISTS trader_market_activity (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    
    -- Activity Metrics
    total_trades INT DEFAULT 0,
    total_volume DECIMAL(20,8),
    net_position DECIMAL(20,8),  -- Current position (positive = long)
    realized_pnl DECIMAL(20,8),
    unrealized_pnl DECIMAL(20,8),
    
    -- Entry/Exit
    first_trade_timestamp TIMESTAMP,
    last_trade_timestamp TIMESTAMP,
    avg_entry_price DECIMAL(10,6),
    is_active BOOLEAN DEFAULT TRUE,
    
    -- Timestamps
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Constraints
    UNIQUE(trader_id, market_id)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_trader_market_trader ON trader_market_activity(trader_id);
CREATE INDEX IF NOT EXISTS idx_trader_market_market ON trader_market_activity(market_id);
CREATE INDEX IF NOT EXISTS idx_trader_market_volume ON trader_market_activity(total_volume DESC);

-- ============================================
-- 6. WHALE ALERTS TABLE
-- ============================================
-- Real-time whale activity monitoring
CREATE TABLE IF NOT EXISTS whale_alerts (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL,
    market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
    
    -- Alert Details
    alert_type VARCHAR(50),  -- 'large_buy', 'large_sell', 'position_reversal', 'new_entry', 'exit'
    trade_size DECIMAL(20,8),
    trade_price DECIMAL(10,6),
    position_change DECIMAL(20,8),  -- How much their position changed
    
    -- Context
    trader_win_rate DECIMAL(5,4),  -- This whale's historical win rate
    trader_tier VARCHAR(20),  -- 'mega_whale', 'whale', 'large_trader'
    
    -- Timestamps
    timestamp TIMESTAMP DEFAULT NOW(),
    
    -- Notification Status
    notified BOOLEAN DEFAULT FALSE,
    notification_channels TEXT[]  -- ['telegram', 'email', 'dashboard']
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_whale_alerts_timestamp ON whale_alerts(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_market ON whale_alerts(market_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_trader ON whale_alerts(trader_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_whale_alerts_notified ON whale_alerts(notified) WHERE notified = FALSE;

-- ============================================
-- VERIFICATION QUERIES
-- ============================================
-- Run these to verify the migration succeeded

-- Check all tables exist
DO $$
BEGIN
    RAISE NOTICE 'Verifying migration 017...';
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'trader_profiles') THEN
        RAISE NOTICE '✓ trader_profiles table created';
    END IF;
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'market_success_metrics') THEN
        RAISE NOTICE '✓ market_success_metrics table created';
    END IF;
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'market_flow_metrics') THEN
        RAISE NOTICE '✓ market_flow_metrics table created';
    END IF;
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'cross_market_correlations') THEN
        RAISE NOTICE '✓ cross_market_correlations table created';
    END IF;
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'trader_market_activity') THEN
        RAISE NOTICE '✓ trader_market_activity table created';
    END IF;
    
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'whale_alerts') THEN
        RAISE NOTICE '✓ whale_alerts table created';
    END IF;
    
    RAISE NOTICE 'Migration 017 verification complete!';
END $$;
