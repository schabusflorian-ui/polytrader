-- Migration 018: Add Performance Rankings and Insider Detection Tables
-- 
-- This migration adds comprehensive tables for:
-- 1. Performance leaderboards (rankings by various metrics)
-- 2. Composite performance scores
-- 3. Insider detection scores and signals
-- 4. Insider alerts
-- 5. Copy-trading signals
-- 6. Whale position snapshots (for monitoring)

-- ============================================================================
-- PERFORMANCE LEADERBOARDS
-- ============================================================================

-- Performance rankings (updated daily)
-- Tracks trader rankings across multiple dimensions
CREATE TABLE IF NOT EXISTS trader_performance_rankings (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    ranking_type VARCHAR(50) NOT NULL,  -- 'total_pnl', 'win_rate', 'roi', 'sharpe', 'consistency', 'volume'
    rank INT NOT NULL,
    score DECIMAL(20,8) NOT NULL,
    percentile DECIMAL(5,2),  -- 0-100
    calculated_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(trader_id, ranking_type, calculated_date)
);

CREATE INDEX idx_performance_rankings_type_rank 
    ON trader_performance_rankings(ranking_type, rank);
CREATE INDEX idx_performance_rankings_date 
    ON trader_performance_rankings(calculated_date DESC);
CREATE INDEX idx_performance_rankings_trader 
    ON trader_performance_rankings(trader_id);

COMMENT ON TABLE trader_performance_rankings IS 'Daily rankings of traders across various performance metrics';
COMMENT ON COLUMN trader_performance_rankings.ranking_type IS 'Type of ranking: total_pnl, win_rate, roi, sharpe, consistency, volume';
COMMENT ON COLUMN trader_performance_rankings.percentile IS 'Percentile rank (0-100), higher is better';


-- Composite performance scores
-- Weighted average of all ranking dimensions
CREATE TABLE IF NOT EXISTS trader_composite_scores (
    trader_id VARCHAR(255) PRIMARY KEY REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    composite_score DECIMAL(10,4) NOT NULL,  -- Weighted average of all rankings (0-100)
    pnl_score DECIMAL(5,2),  -- Individual component scores
    winrate_score DECIMAL(5,2),
    roi_score DECIMAL(5,2),
    sharpe_score DECIMAL(5,2),
    consistency_score DECIMAL(5,2),
    volume_score DECIMAL(5,2),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_composite_scores_score 
    ON trader_composite_scores(composite_score DESC);

COMMENT ON TABLE trader_composite_scores IS 'Composite performance scores combining multiple metrics';
COMMENT ON COLUMN trader_composite_scores.composite_score IS 'Overall score (0-100) weighted across all dimensions';


-- ============================================================================
-- INSIDER DETECTION
-- ============================================================================

-- Insider detection scores
-- Tracks suspicious trading patterns that may indicate insider information
CREATE TABLE IF NOT EXISTS insider_scores (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    insider_score DECIMAL(3,2) NOT NULL,  -- 0-1, higher = more suspicious
    win_rate DECIMAL(5,4),
    early_entry_score DECIMAL(3,2),  -- Consistently enters before major moves
    category_specialist_score DECIMAL(3,2),  -- Unusually accurate in specific categories
    prenews_positioning_score DECIMAL(3,2),  -- Large positions before news
    timing_consistency_score DECIMAL(3,2),  -- Consistent timing patterns
    confidence DECIMAL(3,2),  -- Confidence in the insider score
    signals JSONB,  -- Array of detected signals with details
    calculated_date TIMESTAMP DEFAULT NOW(),
    flagged_for_review BOOLEAN DEFAULT FALSE,
    reviewed BOOLEAN DEFAULT FALSE,
    review_notes TEXT
);

CREATE INDEX idx_insider_scores_score ON insider_scores(insider_score DESC);
CREATE INDEX idx_insider_scores_flagged ON insider_scores(flagged_for_review) 
    WHERE flagged_for_review = TRUE;
CREATE INDEX idx_insider_scores_trader ON insider_scores(trader_id);
CREATE INDEX idx_insider_scores_date ON insider_scores(calculated_date DESC);

COMMENT ON TABLE insider_scores IS 'Insider trading detection scores and signals';
COMMENT ON COLUMN insider_scores.insider_score IS 'Overall insider suspicion score (0-1), higher = more suspicious';
COMMENT ON COLUMN insider_scores.signals IS 'JSON array of detected insider signals with evidence';


-- Insider alerts (for monitoring)
-- Real-time alerts for suspicious trading patterns
CREATE TABLE IF NOT EXISTS insider_alerts (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL,
    alert_type VARCHAR(50) NOT NULL,  -- 'high_score', 'unusual_pattern', 'category_specialist', 'early_entry', 'prenews'
    market_id VARCHAR(255),
    market_title TEXT,
    description TEXT NOT NULL,
    score DECIMAL(3,2),
    evidence JSONB,  -- Supporting evidence for the alert
    timestamp TIMESTAMP DEFAULT NOW(),
    reviewed BOOLEAN DEFAULT FALSE,
    review_outcome VARCHAR(50),  -- 'false_positive', 'confirmed', 'inconclusive'
    review_notes TEXT,
    reviewed_at TIMESTAMP,
    reviewed_by VARCHAR(255)
);

CREATE INDEX idx_insider_alerts_trader ON insider_alerts(trader_id);
CREATE INDEX idx_insider_alerts_type ON insider_alerts(alert_type);
CREATE INDEX idx_insider_alerts_unreviewed ON insider_alerts(reviewed) 
    WHERE reviewed = FALSE;
CREATE INDEX idx_insider_alerts_timestamp ON insider_alerts(timestamp DESC);

COMMENT ON TABLE insider_alerts IS 'Real-time alerts for suspicious trading patterns';
COMMENT ON COLUMN insider_alerts.evidence IS 'JSON object with supporting evidence (trades, timing, etc.)';


-- ============================================================================
-- COPY-TRADING SIGNALS
-- ============================================================================

-- Copy-trading signals
-- Signals generated by following top performers
CREATE TABLE IF NOT EXISTS copytrading_signals (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) NOT NULL REFERENCES outcomes(id) ON DELETE CASCADE,
    direction VARCHAR(10) NOT NULL,  -- 'BUY' or 'SELL'
    source_trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    source_trader_score DECIMAL(5,2),  -- Composite score of source trader
    source_trader_win_rate DECIMAL(5,4),
    position_size_suggestion DECIMAL(20,8),  -- Suggested position size
    confidence DECIMAL(3,2) NOT NULL,  -- Signal confidence (0-1)
    generated_at TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP,  -- Optional expiration time
    executed BOOLEAN DEFAULT FALSE,
    execution_price DECIMAL(5,4),
    execution_size DECIMAL(20,8),
    execution_timestamp TIMESTAMP,
    execution_result JSONB  -- Store outcome if executed
);

CREATE INDEX idx_copytrading_signals_confidence 
    ON copytrading_signals(confidence DESC, generated_at DESC);
CREATE INDEX idx_copytrading_signals_unexecuted 
    ON copytrading_signals(executed) WHERE executed = FALSE;
CREATE INDEX idx_copytrading_signals_market 
    ON copytrading_signals(market_id);
CREATE INDEX idx_copytrading_signals_trader 
    ON copytrading_signals(source_trader_id);
CREATE INDEX idx_copytrading_signals_generated 
    ON copytrading_signals(generated_at DESC);

COMMENT ON TABLE copytrading_signals IS 'Trading signals generated by following top performers';
COMMENT ON COLUMN copytrading_signals.confidence IS 'Signal confidence (0-1) based on trader performance and market conditions';
COMMENT ON COLUMN copytrading_signals.execution_result IS 'JSON object with execution outcome (P&L, duration, etc.)';


-- ============================================================================
-- WHALE POSITION SNAPSHOTS
-- ============================================================================

-- Whale position snapshots
-- Historical snapshots of whale positions for change detection
CREATE TABLE IF NOT EXISTS whale_position_snapshots (
    id SERIAL PRIMARY KEY,
    whale_address VARCHAR(255) NOT NULL,
    snapshot_timestamp TIMESTAMP NOT NULL DEFAULT NOW(),
    positions JSONB NOT NULL,  -- Array of position objects from API
    total_value DECIMAL(20,8),
    total_pnl DECIMAL(20,8),
    realized_pnl DECIMAL(20,8),
    position_count INT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_whale_snapshots_address 
    ON whale_position_snapshots(whale_address, snapshot_timestamp DESC);
CREATE INDEX idx_whale_snapshots_timestamp 
    ON whale_position_snapshots(snapshot_timestamp DESC);

COMMENT ON TABLE whale_position_snapshots IS 'Historical snapshots of whale positions for monitoring and analysis';
COMMENT ON COLUMN whale_position_snapshots.positions IS 'JSON array of position objects from Polymarket API';


-- ============================================================================
-- TIMING ANALYSIS
-- ============================================================================

-- Market timing analysis
-- Tracks when traders enter/exit relative to major price moves
CREATE TABLE IF NOT EXISTS market_timing_analysis (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    market_id VARCHAR(255) NOT NULL REFERENCES markets(id) ON DELETE CASCADE,
    outcome_id VARCHAR(255) NOT NULL REFERENCES outcomes(id) ON DELETE CASCADE,
    entry_timestamp TIMESTAMP,
    exit_timestamp TIMESTAMP,
    major_move_timestamp TIMESTAMP,  -- When the major price move occurred
    hours_before_move DECIMAL(10,2),  -- Hours between entry and major move
    entry_price DECIMAL(5,4),
    move_start_price DECIMAL(5,4),
    move_end_price DECIMAL(5,4),
    price_change_percent DECIMAL(10,4),
    position_size DECIMAL(20,8),
    pnl DECIMAL(20,8),
    early_entry BOOLEAN,  -- TRUE if entered 1-72 hours before major move
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_timing_analysis_trader 
    ON market_timing_analysis(trader_id);
CREATE INDEX idx_timing_analysis_market 
    ON market_timing_analysis(market_id);
CREATE INDEX idx_timing_analysis_early 
    ON market_timing_analysis(early_entry) WHERE early_entry = TRUE;
CREATE INDEX idx_timing_analysis_hours 
    ON market_timing_analysis(hours_before_move);

COMMENT ON TABLE market_timing_analysis IS 'Analysis of trader entry/exit timing relative to major price moves';
COMMENT ON COLUMN market_timing_analysis.early_entry IS 'TRUE if trader entered 1-72 hours before a major price move';


-- ============================================================================
-- CATEGORY ACCURACY TRACKING
-- ============================================================================

-- Category-specific accuracy
-- Tracks trader accuracy in specific market categories (for insider detection)
CREATE TABLE IF NOT EXISTS trader_category_accuracy (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    category VARCHAR(100) NOT NULL,
    total_positions INT NOT NULL DEFAULT 0,
    profitable_positions INT NOT NULL DEFAULT 0,
    accuracy DECIMAL(5,4),  -- Win rate in this category
    total_pnl DECIMAL(20,8),
    avg_position_size DECIMAL(20,8),
    last_updated TIMESTAMP DEFAULT NOW(),
    UNIQUE(trader_id, category)
);

CREATE INDEX idx_category_accuracy_trader 
    ON trader_category_accuracy(trader_id);
CREATE INDEX idx_category_accuracy_category 
    ON trader_category_accuracy(category);
CREATE INDEX idx_category_accuracy_accuracy 
    ON trader_category_accuracy(accuracy DESC);

COMMENT ON TABLE trader_category_accuracy IS 'Trader accuracy broken down by market category';
COMMENT ON COLUMN trader_category_accuracy.accuracy IS 'Win rate (0-1) in this specific category';


-- ============================================================================
-- PERFORMANCE HISTORY
-- ============================================================================

-- Historical performance metrics
-- Time-series data for tracking trader performance over time
CREATE TABLE IF NOT EXISTS trader_performance_history (
    id SERIAL PRIMARY KEY,
    trader_id VARCHAR(255) NOT NULL REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
    snapshot_date DATE NOT NULL,
    total_pnl DECIMAL(20,8),
    realized_pnl DECIMAL(20,8),
    win_rate DECIMAL(5,4),
    total_volume DECIMAL(20,8),
    position_count INT,
    sharpe_ratio DECIMAL(10,4),
    roi DECIMAL(10,4),
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(trader_id, snapshot_date)
);

CREATE INDEX idx_performance_history_trader 
    ON trader_performance_history(trader_id, snapshot_date DESC);
CREATE INDEX idx_performance_history_date 
    ON trader_performance_history(snapshot_date DESC);

COMMENT ON TABLE trader_performance_history IS 'Time-series performance metrics for tracking trader evolution';


-- ============================================================================
-- VIEWS FOR ANALYSIS
-- ============================================================================

-- Top performers view
CREATE OR REPLACE VIEW top_performers AS
SELECT 
    tp.trader_id,
    tp.total_pnl,
    tp.win_rate,
    tp.total_volume_traded,
    tp.trader_tier,
    tcs.composite_score,
    tcs.pnl_score,
    tcs.winrate_score,
    tcs.roi_score,
    tp.api_last_updated
FROM trader_profiles tp
LEFT JOIN trader_composite_scores tcs ON tp.trader_id = tcs.trader_id
WHERE tp.total_trades >= 20  -- Minimum statistical significance
  AND tp.api_last_updated > NOW() - INTERVAL '7 days'  -- Recent data
ORDER BY tcs.composite_score DESC NULLS LAST, tp.total_pnl DESC
LIMIT 100;

COMMENT ON VIEW top_performers IS 'Top 100 traders by composite performance score';


-- Insider suspects view
CREATE OR REPLACE VIEW insider_suspects AS
SELECT 
    ins.trader_id,
    ins.insider_score,
    ins.win_rate,
    ins.early_entry_score,
    ins.category_specialist_score,
    ins.prenews_positioning_score,
    ins.confidence,
    ins.calculated_date,
    tp.total_pnl,
    tp.total_trades,
    tp.trader_tier
FROM insider_scores ins
JOIN trader_profiles tp ON ins.trader_id = tp.trader_id
WHERE ins.insider_score > 0.7  -- High suspicion threshold
  AND ins.flagged_for_review = FALSE
ORDER BY ins.insider_score DESC, ins.confidence DESC;

COMMENT ON VIEW insider_suspects IS 'Traders with high insider suspicion scores pending review';


-- Active copy signals view
CREATE OR REPLACE VIEW active_copy_signals AS
SELECT 
    cs.*,
    m.question as market_question,
    o.name as outcome_name,
    tp.trader_tier,
    tp.total_pnl as trader_total_pnl
FROM copytrading_signals cs
JOIN markets m ON cs.market_id = m.id
JOIN outcomes o ON cs.outcome_id = o.id
JOIN trader_profiles tp ON cs.source_trader_id = tp.trader_id
WHERE cs.executed = FALSE
  AND (cs.expires_at IS NULL OR cs.expires_at > NOW())
ORDER BY cs.confidence DESC, cs.generated_at DESC;

COMMENT ON VIEW active_copy_signals IS 'Active copy-trading signals ready for execution';


-- ============================================================================
-- GRANT PERMISSIONS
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
VALUES (18, NOW())
ON CONFLICT (version) DO NOTHING;
