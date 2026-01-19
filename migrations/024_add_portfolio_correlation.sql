-- Migration 024: Add Portfolio Correlation Tracking
-- 
-- Jim Simons / Professional Gamblers: "10 bets at 80% correlation = 2-3 effective bets, not 10.
-- You need to track correlation or your Kelly will overbet."
-- 
-- Tracks correlations between positions to prevent portfolio blow-ups.

CREATE TABLE IF NOT EXISTS portfolio_correlations (
    id SERIAL PRIMARY KEY,
    position_id_1 VARCHAR(255) NOT NULL,
    position_id_2 VARCHAR(255) NOT NULL,
    correlation NUMERIC NOT NULL CHECK (correlation >= -1 AND correlation <= 1),
    calculation_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    lookback_hours INT NOT NULL DEFAULT 168,  -- 7 days
    n_observations INT NOT NULL,
    p_value NUMERIC,  -- Statistical significance of correlation
    is_significant BOOLEAN,  -- True if p_value < 0.05
    CHECK (position_id_1 < position_id_2),  -- Ensure canonical ordering
    UNIQUE(position_id_1, position_id_2, calculation_timestamp)
);

-- Indexes for correlation queries
CREATE INDEX IF NOT EXISTS idx_corr_position_1 ON portfolio_correlations(position_id_1, calculation_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_corr_position_2 ON portfolio_correlations(position_id_2, calculation_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_corr_timestamp ON portfolio_correlations(calculation_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_corr_high_correlation ON portfolio_correlations(ABS(correlation) DESC) 
    WHERE ABS(correlation) > 0.5;

-- Partial index for recent correlations (last 24 hours)
-- Note: Removed WHERE clause with NOW() as it's not IMMUTABLE
-- CREATE INDEX IF NOT EXISTS idx_corr_recent ON portfolio_correlations(calculation_timestamp DESC);

-- Table for active positions (snapshot of current portfolio)
CREATE TABLE IF NOT EXISTS active_positions (
    id SERIAL PRIMARY KEY,
    position_id VARCHAR(255) UNIQUE NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    position_size NUMERIC NOT NULL CHECK (position_size > 0),
    entry_price NUMERIC NOT NULL CHECK (entry_price >= 0 AND entry_price <= 1),
    current_price NUMERIC CHECK (current_price >= 0 AND current_price <= 1),
    unrealized_pnl NUMERIC,
    position_std NUMERIC,  -- Standard deviation of returns
    category VARCHAR(100),
    strategy_name VARCHAR(100),
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

-- Indexes for position queries
CREATE INDEX IF NOT EXISTS idx_active_positions_market ON active_positions(market_id);
CREATE INDEX IF NOT EXISTS idx_active_positions_strategy ON active_positions(strategy_name) WHERE strategy_name IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_active_positions_category ON active_positions(category) WHERE category IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_active_positions_size ON active_positions(position_size DESC);

-- Materialized view for portfolio risk summary
CREATE MATERIALIZED VIEW IF NOT EXISTS portfolio_risk_summary AS
WITH position_stats AS (
    SELECT 
        COUNT(*) as n_positions,
        SUM(position_size) as total_exposure,
        SUM(unrealized_pnl) as total_unrealized_pnl,
        MAX(position_size) as max_position_size
    FROM active_positions
),
correlation_stats AS (
    SELECT 
        AVG(correlation) as avg_correlation
    FROM portfolio_correlations
    WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
),
concentration_calc AS (
    SELECT 
        COUNT(*) as violations
    FROM active_positions, position_stats
    WHERE position_size / NULLIF(position_stats.total_exposure, 0) > 0.10
)
SELECT 
    ps.n_positions,
    ps.total_exposure,
    ps.total_unrealized_pnl,
    COALESCE(cs.avg_correlation, 0) as avg_correlation,
    ps.n_positions / (1.0 + (ps.n_positions - 1) * COALESCE(cs.avg_correlation, 0)) as effective_n_positions,
    ps.max_position_size / NULLIF(ps.total_exposure, 0) as max_concentration,
    cc.violations as concentration_violations,
    NOW() as last_updated
FROM position_stats ps
CROSS JOIN correlation_stats cs
CROSS JOIN concentration_calc cc;

-- Index on materialized view
CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_risk_summary_refresh ON portfolio_risk_summary(last_updated);

-- Materialized view for concentration risk by category
CREATE MATERIALIZED VIEW IF NOT EXISTS category_concentration AS
SELECT 
    category,
    COUNT(*) as n_positions,
    SUM(position_size) as category_exposure,
    (SUM(position_size) / NULLIF((SELECT SUM(position_size) FROM active_positions), 0)) * 100 as pct_of_portfolio,
    CASE 
        WHEN (SUM(position_size) / NULLIF((SELECT SUM(position_size) FROM active_positions), 0)) > 0.30 
        THEN true 
        ELSE false 
    END as exceeds_limit,
    NOW() as last_updated
FROM active_positions
WHERE category IS NOT NULL
GROUP BY category;

-- Index on materialized view
CREATE UNIQUE INDEX IF NOT EXISTS idx_category_concentration_category ON category_concentration(category);

COMMENT ON TABLE portfolio_correlations IS 'Pairwise correlations between positions for portfolio risk management';
COMMENT ON COLUMN portfolio_correlations.correlation IS 'Pearson correlation coefficient (-1 to 1)';
COMMENT ON COLUMN portfolio_correlations.lookback_hours IS 'Hours of historical data used for calculation';
COMMENT ON TABLE active_positions IS 'Snapshot of current portfolio positions';
COMMENT ON MATERIALIZED VIEW portfolio_risk_summary IS 'Aggregate portfolio risk metrics (refresh before use)';
COMMENT ON MATERIALIZED VIEW category_concentration IS 'Position concentration by market category';
