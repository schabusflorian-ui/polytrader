-- Migration: Add trader performance history for time-series tracking
-- Purpose: Track how trader rankings and performance metrics change over time
-- Date: 2026-01-19

-- Table: trader_performance_history
-- Stores daily snapshots of trader performance metrics and rankings
CREATE TABLE trader_performance_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    recorded_date DATE NOT NULL,
    trader_address VARCHAR(255) NOT NULL,
    
    -- Performance snapshot
    total_pnl NUMERIC NOT NULL,
    win_rate NUMERIC NOT NULL,
    total_trades INTEGER NOT NULL,
    total_volume NUMERIC,
    sharpe_ratio NUMERIC,
    consistency_score NUMERIC,
    roi NUMERIC,
    composite_score NUMERIC NOT NULL,
    
    -- Rankings snapshot (position in leaderboards)
    pnl_rank INTEGER,
    winrate_rank INTEGER,
    roi_rank INTEGER,
    sharpe_rank INTEGER,
    consistency_rank INTEGER,
    volume_rank INTEGER,
    composite_rank INTEGER,
    
    -- Change indicators (vs previous day)
    pnl_change NUMERIC,
    winrate_change NUMERIC,
    rank_change INTEGER,
    
    -- Audit
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- One record per trader per day
    CONSTRAINT unique_trader_date UNIQUE (recorded_date, trader_address)
);

-- Indexes for efficient queries

-- Query by date (for daily snapshots)
CREATE INDEX idx_trader_history_date ON trader_performance_history(recorded_date DESC);

-- Query by trader (for trader-specific time series)
CREATE INDEX idx_trader_history_trader ON trader_performance_history(trader_address, recorded_date DESC);

-- Query top performers by date
CREATE INDEX idx_trader_history_composite ON trader_performance_history(recorded_date DESC, composite_score DESC);

-- Find rising stars (improving rapidly)
CREATE INDEX idx_trader_history_rank_change ON trader_performance_history(recorded_date DESC, rank_change DESC NULLS LAST)
WHERE rank_change IS NOT NULL;

-- Query by specific ranking category
CREATE INDEX idx_trader_history_pnl_rank ON trader_performance_history(recorded_date DESC, pnl_rank)
WHERE pnl_rank IS NOT NULL;

CREATE INDEX idx_trader_history_winrate_rank ON trader_performance_history(recorded_date DESC, winrate_rank)
WHERE winrate_rank IS NOT NULL;

-- Comments for documentation
COMMENT ON TABLE trader_performance_history IS 'Daily snapshots of trader performance metrics and leaderboard rankings for time-series analysis';
COMMENT ON COLUMN trader_performance_history.recorded_date IS 'Date of the performance snapshot';
COMMENT ON COLUMN trader_performance_history.composite_score IS 'Weighted average of all performance dimensions (0-1)';
COMMENT ON COLUMN trader_performance_history.rank_change IS 'Change in composite rank from previous day (positive = moved up)';
COMMENT ON COLUMN trader_performance_history.pnl_change IS 'Change in total P&L from previous day';
COMMENT ON COLUMN trader_performance_history.winrate_change IS 'Change in win rate from previous day';

-- View: recent_rising_stars
-- Traders who have improved consistently over the past week
CREATE VIEW recent_rising_stars AS
SELECT 
    trader_address,
    AVG(rank_change) as avg_rank_improvement,
    COUNT(*) as consecutive_days,
    MAX(recorded_date) as latest_date,
    (SELECT composite_score FROM trader_performance_history tph2 
     WHERE tph2.trader_address = tph.trader_address 
     ORDER BY recorded_date DESC LIMIT 1) as current_score
FROM trader_performance_history tph
WHERE recorded_date >= CURRENT_DATE - INTERVAL '7 days'
  AND rank_change > 0
GROUP BY trader_address
HAVING COUNT(*) >= 5  -- At least 5 days of improvement
ORDER BY avg_rank_improvement DESC;

-- View: trader_momentum
-- Recent momentum indicators for all traders
CREATE VIEW trader_momentum AS
SELECT 
    trader_address,
    MAX(CASE WHEN recorded_date = CURRENT_DATE THEN composite_score END) as current_score,
    MAX(CASE WHEN recorded_date = CURRENT_DATE - 7 THEN composite_score END) as score_7d_ago,
    MAX(CASE WHEN recorded_date = CURRENT_DATE THEN composite_rank END) as current_rank,
    MAX(CASE WHEN recorded_date = CURRENT_DATE - 7 THEN composite_rank END) as rank_7d_ago,
    MAX(CASE WHEN recorded_date = CURRENT_DATE THEN composite_score END) - 
        MAX(CASE WHEN recorded_date = CURRENT_DATE - 7 THEN composite_score END) as score_change_7d,
    MAX(CASE WHEN recorded_date = CURRENT_DATE - 7 THEN composite_rank END) - 
        MAX(CASE WHEN recorded_date = CURRENT_DATE THEN composite_rank END) as rank_improvement_7d
FROM trader_performance_history
WHERE recorded_date >= CURRENT_DATE - INTERVAL '7 days'
GROUP BY trader_address;

COMMENT ON VIEW recent_rising_stars IS 'Traders showing consistent improvement over the past week';
COMMENT ON VIEW trader_momentum IS 'Performance momentum indicators comparing current vs 7 days ago';
