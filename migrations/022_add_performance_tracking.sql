-- Migration 022: Add Performance Tracking
-- 
-- Professional Gamblers: "Show me your win rate and profit factor. 1000 bets will prove 
-- if you're profitable."
-- 
-- Tracks actual betting results to measure real-world performance.

CREATE TABLE IF NOT EXISTS bet_results (
    id SERIAL PRIMARY KEY,
    bet_id VARCHAR(255) UNIQUE NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    bet_size NUMERIC NOT NULL CHECK (bet_size > 0),
    bet_price NUMERIC NOT NULL CHECK (bet_price >= 0 AND bet_price <= 1),
    outcome BOOLEAN NOT NULL,  -- True = won, False = lost
    profit_loss NUMERIC NOT NULL,
    realized_return NUMERIC,  -- (profit_loss / bet_size) as percentage
    category VARCHAR(100),
    strategy_name VARCHAR(100),
    bet_timestamp TIMESTAMPTZ NOT NULL,
    resolution_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    days_to_resolution INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

-- Indexes for performance analysis
CREATE INDEX IF NOT EXISTS idx_bet_results_market_id ON bet_results(market_id);
CREATE INDEX IF NOT EXISTS idx_bet_results_outcome_id ON bet_results(outcome_id);
CREATE INDEX IF NOT EXISTS idx_bet_results_resolution_ts ON bet_results(resolution_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_bet_results_strategy ON bet_results(strategy_name) WHERE strategy_name IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_bet_results_category ON bet_results(category) WHERE category IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_bet_results_outcome ON bet_results(outcome, resolution_timestamp DESC);

-- Composite index for win rate by category
CREATE INDEX IF NOT EXISTS idx_bet_results_category_outcome ON bet_results(category, outcome) 
    WHERE category IS NOT NULL;

-- Partial index for recent performance (last 90 days)
-- Note: Removed WHERE clause with NOW() as it's not IMMUTABLE
-- CREATE INDEX IF NOT EXISTS idx_bet_results_recent ON bet_results(resolution_timestamp DESC, outcome);

-- Materialized view for performance summary (refreshed periodically)
CREATE MATERIALIZED VIEW IF NOT EXISTS performance_summary AS
SELECT 
    COUNT(*) as total_bets,
    SUM(CASE WHEN outcome = TRUE THEN 1 ELSE 0 END) as wins,
    SUM(CASE WHEN outcome = FALSE THEN 1 ELSE 0 END) as losses,
    AVG(CASE WHEN outcome = TRUE THEN 1.0 ELSE 0.0 END) * 100 as win_rate_pct,
    SUM(profit_loss) as total_pnl,
    SUM(bet_size) as total_risked,
    (SUM(profit_loss) / NULLIF(SUM(bet_size), 0)) * 100 as roi_pct,
    SUM(CASE WHEN profit_loss > 0 THEN profit_loss ELSE 0 END) as gross_profit,
    ABS(SUM(CASE WHEN profit_loss < 0 THEN profit_loss ELSE 0 END)) as gross_loss,
    SUM(CASE WHEN profit_loss > 0 THEN profit_loss ELSE 0 END) / 
        NULLIF(ABS(SUM(CASE WHEN profit_loss < 0 THEN profit_loss ELSE 0 END)), 0) as profit_factor,
    AVG(CASE WHEN outcome = TRUE THEN profit_loss ELSE NULL END) as avg_winner,
    AVG(CASE WHEN outcome = FALSE THEN ABS(profit_loss) ELSE NULL END) as avg_loser,
    NOW() as last_updated
FROM bet_results;

-- Index on materialized view
CREATE UNIQUE INDEX IF NOT EXISTS idx_performance_summary_refresh ON performance_summary(last_updated);

-- Materialized view for performance by strategy
CREATE MATERIALIZED VIEW IF NOT EXISTS performance_by_strategy AS
SELECT 
    strategy_name,
    COUNT(*) as total_bets,
    SUM(CASE WHEN outcome = TRUE THEN 1 ELSE 0 END) as wins,
    AVG(CASE WHEN outcome = TRUE THEN 1.0 ELSE 0.0 END) * 100 as win_rate_pct,
    SUM(profit_loss) as total_pnl,
    (SUM(profit_loss) / NULLIF(SUM(bet_size), 0)) * 100 as roi_pct,
    SUM(CASE WHEN profit_loss > 0 THEN profit_loss ELSE 0 END) / 
        NULLIF(ABS(SUM(CASE WHEN profit_loss < 0 THEN profit_loss ELSE 0 END)), 0) as profit_factor,
    NOW() as last_updated
FROM bet_results
WHERE strategy_name IS NOT NULL
GROUP BY strategy_name;

-- Index on materialized view
CREATE UNIQUE INDEX IF NOT EXISTS idx_performance_by_strategy_name ON performance_by_strategy(strategy_name);

COMMENT ON TABLE bet_results IS 'Tracks actual bet outcomes for performance measurement';
COMMENT ON COLUMN bet_results.outcome IS 'True if bet won, False if bet lost';
COMMENT ON COLUMN bet_results.profit_loss IS 'Actual P&L in dollars (positive = profit, negative = loss)';
COMMENT ON COLUMN bet_results.realized_return IS 'Return as percentage of bet size';
COMMENT ON MATERIALIZED VIEW performance_summary IS 'Aggregate performance metrics (refresh periodically)';
COMMENT ON MATERIALIZED VIEW performance_by_strategy IS 'Performance breakdown by strategy (refresh periodically)';
