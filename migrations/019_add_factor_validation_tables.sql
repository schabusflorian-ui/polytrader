-- Migration 019: Add Factor Validation Tables
-- Purpose: Track factor predictions, validate against outcomes, verify leaderboard accuracy
-- Professional quant approach: Measure what you predict

-- ============================================
-- Table 1: Factor Predictions
-- Stores factor values at prediction time for validation
-- ============================================

CREATE TABLE IF NOT EXISTS factor_predictions (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    predicted_at TIMESTAMP NOT NULL DEFAULT NOW(),
    
    -- Factor values at prediction time (Phase 3 Professional Whale Factors)
    smart_money_factor NUMERIC(10, 6),
    sentiment_divergence_factor NUMERIC(10, 6),
    crowding_risk_factor NUMERIC(10, 6),
    smart_money_momentum_factor NUMERIC(10, 6),
    tier_performance_factor NUMERIC(10, 6),
    
    -- Traditional factors (for comparison)
    liquidity_factor NUMERIC(10, 6),
    volume_factor NUMERIC(10, 6),
    momentum_factor NUMERIC(10, 6),
    volatility_factor NUMERIC(10, 6),
    
    -- Prediction
    predicted_outcome VARCHAR(10),  -- 'YES' or 'NO' or outcome_id
    confidence NUMERIC(5, 4),       -- 0-1 confidence score
    
    -- Actual outcome (filled on resolution)
    actual_outcome VARCHAR(10),
    resolved_at TIMESTAMP,
    correct BOOLEAN,
    
    -- Performance tracking
    pnl NUMERIC(20, 8),
    trade_id VARCHAR(255),  -- Link to actual trade if executed
    
    -- Metadata
    created_at TIMESTAMP DEFAULT NOW(),
    
    CONSTRAINT fk_factor_predictions_market 
        FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

-- Indexes for efficient querying
CREATE INDEX idx_factor_predictions_market ON factor_predictions(market_id);
CREATE INDEX idx_factor_predictions_outcome ON factor_predictions(outcome_id);
CREATE INDEX idx_factor_predictions_resolved ON factor_predictions(resolved_at);
CREATE INDEX idx_factor_predictions_predicted_at ON factor_predictions(predicted_at);
CREATE INDEX idx_factor_predictions_correct ON factor_predictions(correct) WHERE correct IS NOT NULL;

-- ============================================
-- Table 2: Factor Performance
-- Tracks Information Coefficient (IC) and other validation metrics
-- ============================================

CREATE TABLE IF NOT EXISTS factor_performance (
    factor_name VARCHAR(100) PRIMARY KEY,
    
    -- Information Coefficient (rank correlation with outcomes)
    -- IC > 0.05 = significant, IC > 0.10 = strong, IC > 0.15 = exceptional
    ic_30d NUMERIC(10, 6),
    ic_90d NUMERIC(10, 6),
    ic_365d NUMERIC(10, 6),
    
    -- Win rate when factor > threshold
    win_rate_30d NUMERIC(5, 4),
    win_rate_90d NUMERIC(5, 4),
    win_rate_365d NUMERIC(5, 4),
    
    -- Sample sizes
    predictions_30d INTEGER DEFAULT 0,
    predictions_90d INTEGER DEFAULT 0,
    predictions_365d INTEGER DEFAULT 0,
    
    -- Statistical significance
    p_value_30d NUMERIC(10, 6),
    p_value_90d NUMERIC(10, 6),
    p_value_365d NUMERIC(10, 6),
    
    -- Factor decay analysis
    half_life_days NUMERIC(10, 2),  -- How long until predictiveness halves
    
    -- Factor quality metrics
    sharpe_ratio NUMERIC(10, 4),
    hit_rate NUMERIC(5, 4),  -- % correct predictions
    
    -- Timestamps
    last_calculated TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Insert default rows for all whale factors
INSERT INTO factor_performance (factor_name) VALUES
    ('smart_money_factor'),
    ('sentiment_divergence_factor'),
    ('crowding_risk_factor'),
    ('smart_money_momentum_factor'),
    ('tier_performance_factor'),
    ('liquidity_factor'),
    ('volume_factor'),
    ('momentum_factor'),
    ('volatility_factor')
ON CONFLICT (factor_name) DO NOTHING;

-- ============================================
-- Table 3: Leaderboard Verification
-- Validates that trader classifications are accurate
-- ============================================

CREATE TABLE IF NOT EXISTS leaderboard_verification (
    verification_id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL,
    verified_at TIMESTAMP NOT NULL DEFAULT NOW(),
    
    -- Claimed performance (from Polymarket API/leaderboard)
    claimed_win_rate NUMERIC(5, 4),
    claimed_total_pnl NUMERIC(20, 8),
    claimed_total_volume NUMERIC(20, 8),
    claimed_tier VARCHAR(50),
    claimed_trades INTEGER,
    
    -- Verified performance (from our tracking of resolved markets)
    verified_win_rate NUMERIC(5, 4),
    verified_total_pnl NUMERIC(20, 8),
    verified_trades INTEGER,
    verified_winning_trades INTEGER,
    
    -- Divergence metrics
    win_rate_divergence NUMERIC(5, 4),  -- abs(claimed - verified)
    pnl_divergence NUMERIC(20, 8),
    pnl_divergence_pct NUMERIC(5, 4),   -- Percentage difference
    
    -- Verdict
    is_accurate BOOLEAN,
    accuracy_score NUMERIC(5, 4),  -- 0-1, how accurate the claims are
    notes TEXT,
    
    -- Verification period
    verification_start_date TIMESTAMP,
    verification_end_date TIMESTAMP,
    markets_checked INTEGER,
    
    CONSTRAINT fk_leaderboard_verification_trader 
        FOREIGN KEY (trader_id) REFERENCES trader_profiles(trader_id) ON DELETE CASCADE
);

-- Indexes
CREATE INDEX idx_leaderboard_verification_trader ON leaderboard_verification(trader_id);
CREATE INDEX idx_leaderboard_verification_date ON leaderboard_verification(verified_at);
CREATE INDEX idx_leaderboard_verification_accurate ON leaderboard_verification(is_accurate);
CREATE INDEX idx_leaderboard_verification_divergence ON leaderboard_verification(win_rate_divergence);

-- ============================================
-- Table 4: Factor Correlation Matrix
-- Tracks inter-factor correlations to detect redundancy
-- ============================================

CREATE TABLE IF NOT EXISTS factor_correlations (
    factor_1 VARCHAR(100) NOT NULL,
    factor_2 VARCHAR(100) NOT NULL,
    correlation NUMERIC(10, 6),
    sample_size INTEGER,
    calculated_at TIMESTAMP DEFAULT NOW(),
    
    PRIMARY KEY (factor_1, factor_2),
    
    CONSTRAINT check_factor_order CHECK (factor_1 < factor_2)  -- Avoid duplicate pairs
);

-- ============================================
-- Views for Easy Querying
-- ============================================

-- View: Recent Factor Performance
CREATE OR REPLACE VIEW v_recent_factor_performance AS
SELECT 
    factor_name,
    ic_30d,
    win_rate_30d,
    predictions_30d,
    p_value_30d,
    CASE 
        WHEN ic_30d >= 0.15 THEN 'EXCEPTIONAL'
        WHEN ic_30d >= 0.10 THEN 'STRONG'
        WHEN ic_30d >= 0.05 THEN 'SIGNIFICANT'
        WHEN ic_30d >= 0.03 THEN 'MARGINAL'
        ELSE 'WEAK'
    END as factor_quality,
    last_calculated
FROM factor_performance
WHERE predictions_30d >= 10  -- Minimum sample size
ORDER BY ic_30d DESC NULLS LAST;

-- View: Leaderboard Accuracy Summary
CREATE OR REPLACE VIEW v_leaderboard_accuracy AS
SELECT 
    lv.trader_id,
    tp.trader_tier as current_tier,
    lv.claimed_win_rate,
    lv.verified_win_rate,
    lv.win_rate_divergence,
    lv.is_accurate,
    lv.verified_at,
    tp.total_trades,
    tp.total_pnl
FROM leaderboard_verification lv
JOIN trader_profiles tp ON lv.trader_id = tp.trader_id
WHERE lv.verified_at = (
    SELECT MAX(verified_at) 
    FROM leaderboard_verification 
    WHERE trader_id = lv.trader_id
)
ORDER BY lv.win_rate_divergence DESC;

-- View: Prediction Accuracy by Factor
CREATE OR REPLACE VIEW v_prediction_accuracy_by_factor AS
SELECT 
    DATE_TRUNC('day', predicted_at) as prediction_date,
    COUNT(*) as total_predictions,
    COUNT(*) FILTER (WHERE correct = TRUE) as correct_predictions,
    COUNT(*) FILTER (WHERE correct = FALSE) as incorrect_predictions,
    COUNT(*) FILTER (WHERE correct IS NULL) as unresolved_predictions,
    AVG(CASE WHEN correct THEN 1 ELSE 0 END) FILTER (WHERE correct IS NOT NULL) as accuracy_rate,
    AVG(smart_money_factor) as avg_smart_money_factor,
    AVG(sentiment_divergence_factor) as avg_sentiment_divergence,
    AVG(crowding_risk_factor) as avg_crowding_risk
FROM factor_predictions
GROUP BY DATE_TRUNC('day', predicted_at)
ORDER BY prediction_date DESC;

-- ============================================
-- Functions for Common Operations
-- ============================================

-- Function: Calculate IC for a factor
CREATE OR REPLACE FUNCTION calculate_factor_ic(
    p_factor_name VARCHAR,
    p_lookback_days INTEGER DEFAULT 30
) RETURNS NUMERIC AS $$
DECLARE
    ic_value NUMERIC;
BEGIN
    -- Calculate Spearman rank correlation between factor values and outcomes
    -- Using a simplified version (true Spearman would need ranking)
    WITH factor_outcomes AS (
        SELECT 
            CASE p_factor_name
                WHEN 'smart_money_factor' THEN smart_money_factor
                WHEN 'sentiment_divergence_factor' THEN sentiment_divergence_factor
                WHEN 'crowding_risk_factor' THEN crowding_risk_factor
                WHEN 'smart_money_momentum_factor' THEN smart_money_momentum_factor
                WHEN 'tier_performance_factor' THEN tier_performance_factor
                ELSE NULL
            END as factor_value,
            CASE WHEN correct THEN 1 ELSE 0 END as outcome
        FROM factor_predictions
        WHERE resolved_at >= NOW() - INTERVAL '1 day' * p_lookback_days
          AND correct IS NOT NULL
    )
    SELECT CORR(factor_value, outcome)
    INTO ic_value
    FROM factor_outcomes
    WHERE factor_value IS NOT NULL;
    
    RETURN ic_value;
END;
$$ LANGUAGE plpgsql;

-- Function: Update all factor performance metrics
CREATE OR REPLACE FUNCTION update_factor_performance() RETURNS VOID AS $$
DECLARE
    factor_rec RECORD;
BEGIN
    FOR factor_rec IN 
        SELECT factor_name FROM factor_performance
    LOOP
        UPDATE factor_performance
        SET 
            ic_30d = calculate_factor_ic(factor_rec.factor_name, 30),
            ic_90d = calculate_factor_ic(factor_rec.factor_name, 90),
            ic_365d = calculate_factor_ic(factor_rec.factor_name, 365),
            last_calculated = NOW(),
            updated_at = NOW()
        WHERE factor_name = factor_rec.factor_name;
    END LOOP;
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- Comments for Documentation
-- ============================================

COMMENT ON TABLE factor_predictions IS 'Stores factor values at prediction time for validation against actual outcomes';
COMMENT ON TABLE factor_performance IS 'Tracks Information Coefficient (IC) and validation metrics for each factor';
COMMENT ON TABLE leaderboard_verification IS 'Validates trader classifications by comparing claimed vs verified performance';
COMMENT ON TABLE factor_correlations IS 'Inter-factor correlation matrix to detect redundant factors';

COMMENT ON COLUMN factor_performance.ic_30d IS 'Information Coefficient: Spearman correlation between factor and outcomes. IC>0.05=significant, IC>0.10=strong';
COMMENT ON COLUMN factor_performance.half_life_days IS 'Days until factor predictiveness decays by 50%. Lower = faster decay';
COMMENT ON COLUMN leaderboard_verification.win_rate_divergence IS 'Absolute difference between claimed and verified win rate. Alert if >0.10';

-- ============================================
-- Grant Permissions
-- ============================================

GRANT SELECT, INSERT, UPDATE ON factor_predictions TO polytrader;
GRANT SELECT, UPDATE ON factor_performance TO polytrader;
GRANT SELECT, INSERT, UPDATE ON leaderboard_verification TO polytrader;
GRANT SELECT, INSERT, UPDATE ON factor_correlations TO polytrader;
GRANT SELECT ON v_recent_factor_performance TO polytrader;
GRANT SELECT ON v_leaderboard_accuracy TO polytrader;
GRANT SELECT ON v_prediction_accuracy_by_factor TO polytrader;
GRANT EXECUTE ON FUNCTION calculate_factor_ic TO polytrader;
GRANT EXECUTE ON FUNCTION update_factor_performance TO polytrader;

-- ============================================
-- Migration Complete
-- ============================================

-- Log migration
DO $$
BEGIN
    RAISE NOTICE 'Migration 019 completed: Factor validation tables created';
    RAISE NOTICE 'Tables: factor_predictions, factor_performance, leaderboard_verification, factor_correlations';
    RAISE NOTICE 'Views: v_recent_factor_performance, v_leaderboard_accuracy, v_prediction_accuracy_by_factor';
    RAISE NOTICE 'Functions: calculate_factor_ic, update_factor_performance';
END $$;
