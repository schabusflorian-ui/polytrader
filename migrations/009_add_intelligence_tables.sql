-- Migration 009: Add Intelligence Tables
-- Adds tables for market intelligence, quality scores, opportunities, and alerts

-- Market Intelligence table (latest intelligence per market)
CREATE TABLE IF NOT EXISTS market_intelligence (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL UNIQUE,
    quality_score FLOAT NOT NULL,
    liquidity_score FLOAT NOT NULL,
    efficiency_score FLOAT NOT NULL,
    volatility FLOAT NOT NULL,
    spread FLOAT NOT NULL,
    volume_24h FLOAT NOT NULL,
    liquidity FLOAT NOT NULL,
    price_trend VARCHAR(50) NOT NULL,
    last_updated TIMESTAMP NOT NULL DEFAULT NOW(),
    structural_features JSONB,
    metadata JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_market_intelligence_market_id ON market_intelligence(market_id);
CREATE INDEX idx_market_intelligence_quality_score ON market_intelligence(quality_score DESC);
CREATE INDEX idx_market_intelligence_last_updated ON market_intelligence(last_updated DESC);

-- Intelligence History table (historical snapshots)
CREATE TABLE IF NOT EXISTS intelligence_history (
    id SERIAL PRIMARY KEY,
    snapshot_id VARCHAR(255) NOT NULL UNIQUE,
    market_id VARCHAR(255) NOT NULL,
    quality_score FLOAT NOT NULL,
    liquidity_score FLOAT NOT NULL,
    efficiency_score FLOAT NOT NULL,
    volatility FLOAT NOT NULL,
    spread FLOAT NOT NULL,
    volume_24h FLOAT NOT NULL,
    price_trend VARCHAR(50) NOT NULL,
    snapshot_timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_intelligence_history_market_id ON intelligence_history(market_id);
CREATE INDEX idx_intelligence_history_snapshot_timestamp ON intelligence_history(snapshot_timestamp DESC);
CREATE INDEX idx_intelligence_history_market_timestamp ON intelligence_history(market_id, snapshot_timestamp DESC);

-- Market Quality Scores table
CREATE TABLE IF NOT EXISTS market_quality_scores (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    quality_score FLOAT NOT NULL,
    liquidity_score FLOAT NOT NULL,
    efficiency_score FLOAT NOT NULL,
    volatility_score FLOAT NOT NULL,
    spread_score FLOAT NOT NULL,
    volume_score FLOAT NOT NULL,
    components JSONB,
    timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_quality_scores_market_id ON market_quality_scores(market_id);
CREATE INDEX idx_quality_scores_timestamp ON market_quality_scores(timestamp DESC);
CREATE INDEX idx_quality_scores_market_timestamp ON market_quality_scores(market_id, timestamp DESC);
CREATE INDEX idx_quality_scores_quality_score ON market_quality_scores(quality_score DESC);

-- Trading Opportunities table
CREATE TABLE IF NOT EXISTS trading_opportunities (
    id SERIAL PRIMARY KEY,
    opportunity_id VARCHAR(255) NOT NULL UNIQUE,
    type VARCHAR(50) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    confidence FLOAT NOT NULL,
    expected_edge FLOAT NOT NULL,
    recommended_side VARCHAR(10) NOT NULL,
    current_price FLOAT,
    fair_value FLOAT,
    reasons JSONB,
    detected_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP,
    metadata JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_opportunities_market_id ON trading_opportunities(market_id);
CREATE INDEX idx_opportunities_type ON trading_opportunities(type);
CREATE INDEX idx_opportunities_confidence ON trading_opportunities(confidence DESC);
CREATE INDEX idx_opportunities_detected_at ON trading_opportunities(detected_at DESC);
CREATE INDEX idx_opportunities_expires_at ON trading_opportunities(expires_at) WHERE expires_at IS NOT NULL;

-- Intelligence Alerts table
CREATE TABLE IF NOT EXISTS intelligence_alerts (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255),
    alert_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL,
    message TEXT NOT NULL,
    metadata JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMP,
    resolved_by VARCHAR(255)
);

CREATE INDEX idx_intelligence_alerts_market_id ON intelligence_alerts(market_id);
CREATE INDEX idx_intelligence_alerts_type ON intelligence_alerts(alert_type);
CREATE INDEX idx_intelligence_alerts_severity ON intelligence_alerts(severity);
CREATE INDEX idx_intelligence_alerts_created_at ON intelligence_alerts(created_at DESC);
CREATE INDEX idx_intelligence_alerts_unresolved ON intelligence_alerts(created_at DESC) WHERE resolved_at IS NULL;

-- Market Lifecycle State table (for tracking market states)
CREATE TABLE IF NOT EXISTS market_lifecycle_state (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL UNIQUE,
    current_state VARCHAR(50) NOT NULL,
    previous_state VARCHAR(50),
    state_changed_at TIMESTAMP NOT NULL,
    days_until_close FLOAT,
    last_activity_at TIMESTAMP,
    activity_level VARCHAR(20),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_lifecycle_state_market_id ON market_lifecycle_state(market_id);
CREATE INDEX idx_lifecycle_state_current_state ON market_lifecycle_state(current_state);
CREATE INDEX idx_lifecycle_state_activity_level ON market_lifecycle_state(activity_level);

-- Add update trigger for updated_at columns
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_market_intelligence_updated_at
    BEFORE UPDATE ON market_intelligence
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_market_lifecycle_state_updated_at
    BEFORE UPDATE ON market_lifecycle_state
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Add comments for documentation
COMMENT ON TABLE market_intelligence IS 'Latest market intelligence data for each market';
COMMENT ON TABLE intelligence_history IS 'Historical snapshots of market intelligence for analysis';
COMMENT ON TABLE market_quality_scores IS 'Detailed quality score breakdown for markets';
COMMENT ON TABLE trading_opportunities IS 'Detected trading opportunities across all markets';
COMMENT ON TABLE intelligence_alerts IS 'Alerts generated by intelligence system';
COMMENT ON TABLE market_lifecycle_state IS 'Lifecycle state tracking for each market';
